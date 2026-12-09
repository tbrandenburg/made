import json
import logging
import os
import re
import signal
import subprocess
import time
from datetime import UTC, datetime
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event, Lock
from typing import Literal

from agent_cli import AgentCLI
from opencode_legacy_agent_cli import OpenCodeAgentCLI
from opencode_database_agent_cli import OpenCodeDatabaseAgentCLI
from opencode_v2_agent_cli import OpenCodeV2AgentCLI
from copilot_agent_cli import CopilotAgentCLI
from kiro_agent_cli import KiroAgentCLI
from codex_agent_cli import CodexAgentCLI
from ob1_agent_cli import OB1AgentCLI
from claude_agent_cli import ClaudeCodeAgentCLI
from pi_agent_cli import PiAgentCLI
from config import ensure_directory, get_made_directory, get_workspace_home
from settings_service import read_settings

logger = logging.getLogger(__name__)

_SESSIONS_PATH: Path | None = None
_state_lock = Lock()
_conversation_sessions: dict[str, str] = {}


@dataclass(eq=False)
class AgentRun:
    """One in-flight CLI invocation. Concurrency is the agent CLI's concern."""

    key: str
    cancel: Event = field(default_factory=Event)
    process: subprocess.Popen[str] | None = None
    outcome: Literal["succeeded", "failed", "cancelled"] | None = None


_active_runs: dict[str, set[AgentRun]] = {}


def _get_sessions_path() -> Path:
    global _SESSIONS_PATH
    if _SESSIONS_PATH is None:
        _SESSIONS_PATH = get_made_directory() / "agent_processing.json"
    return _SESSIONS_PATH


def _load_conversation_sessions() -> None:
    path = _get_sessions_path()
    if not path.exists():
        return
    try:
        data = json.loads(path.read_text())
        sessions = data.get("conversationSessions") if isinstance(data, dict) else None
        if not isinstance(sessions, dict):
            return
        with _state_lock:
            for key, value in sessions.items():
                if isinstance(key, str) and isinstance(value, str):
                    _conversation_sessions[key] = value
    except Exception:
        logger.warning("Failed to load conversation sessions", exc_info=True)


def _save_conversation_sessions() -> None:
    try:
        with _state_lock:
            snapshot = dict(_conversation_sessions)
        _get_sessions_path().write_text(
            json.dumps({"conversationSessions": snapshot}, indent=2)
        )
    except Exception:
        logger.warning("Failed to persist conversation sessions", exc_info=True)


_load_conversation_sessions()


def _get_related_keys(lock_key: str) -> set[str]:
    related = {lock_key}
    for k, v in list(_conversation_sessions.items()):
        if k == lock_key or v == lock_key:
            related.add(k)
            related.add(v)
    return related


_AGENTS_CACHE: dict[str, dict] = {}
_CACHE_TTL_SECONDS = 60
REGISTERED_AGENT_CLI_CLASSES: tuple[type[AgentCLI], ...] = (
    OpenCodeDatabaseAgentCLI,
    OpenCodeV2AgentCLI,
    OpenCodeAgentCLI,
    KiroAgentCLI,
    CopilotAgentCLI,
    CodexAgentCLI,
    OB1AgentCLI,
    ClaudeCodeAgentCLI,
    PiAgentCLI,
)


def get_agent_cli(context_path: Path | None = None):
    """Get the appropriate AgentCLI implementation based on settings."""
    try:
        settings = read_settings(context_path)
        agent_cli_setting = settings.get("agentCli", "opencode")

        if agent_cli_setting == "kiro":
            return KiroAgentCLI()
        elif agent_cli_setting == "copilot":
            return CopilotAgentCLI()
        elif agent_cli_setting == "codex":
            return CodexAgentCLI()
        elif agent_cli_setting == "ob1":
            return OB1AgentCLI()
        elif agent_cli_setting == "claude":
            return ClaudeCodeAgentCLI()
        elif agent_cli_setting == "pi":
            return PiAgentCLI()
        elif agent_cli_setting == "opencode":
            return OpenCodeDatabaseAgentCLI()
        elif agent_cli_setting == "opencode-v2":
            return OpenCodeV2AgentCLI()
        elif agent_cli_setting == "opencode-legacy":
            return OpenCodeAgentCLI()
        else:
            # Default to hybrid OpenCode for any other value
            return OpenCodeDatabaseAgentCLI()
    except Exception:
        # Fallback to hybrid OpenCode if settings can't be read
        return OpenCodeDatabaseAgentCLI()


# Backward compatibility for tests
AGENT_CLI = get_agent_cli()


class SessionDirectoryMismatchError(RuntimeError):
    """History exists outside the requested scope; never expose its location."""

    code = "session_directory_mismatch"

    def __init__(self) -> None:
        super().__init__(
            "This session belongs to a different directory and cannot be loaded here. "
            "Start a new session, or ask an operator to verify its intended location before recovery."
        )


# Helper functions for backward compatibility with tests
def _to_milliseconds(raw_value: object) -> int | None:
    """Convert value to milliseconds timestamp."""
    try:
        return int(float(raw_value))  # type: ignore
    except (TypeError, ValueError):
        return None


def _format_timestamp(raw_timestamp: int | float | str | None) -> str:
    """Format timestamp to ISO string."""
    try:
        timestamp_value = (
            float(raw_timestamp) / 1000 if raw_timestamp is not None else None
        )
    except (TypeError, ValueError):
        timestamp_value = None

    dt = (
        datetime.fromtimestamp(timestamp_value, tz=UTC)
        if timestamp_value is not None
        else datetime.now(UTC)
    )
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _format_timestamp_optional(raw_timestamp: int | float | str | None) -> str | None:
    """Format timestamp to ISO string or None."""
    millis = _to_milliseconds(raw_timestamp)
    if millis is None:
        return None

    dt = datetime.fromtimestamp(millis / 1000, tz=UTC)
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _resolve_message_timestamp(message_info: dict[str, object]) -> int | None:
    """Extract timestamp from message info."""
    time_info = message_info.get("time") or {}
    if not isinstance(time_info, dict):
        return None

    for key in ("created", "start", "completed", "end", "updated"):
        resolved = _to_milliseconds(time_info.get(key))
        if resolved is not None:
            return resolved
    return None


def _is_missing_session_error(error_message: str | None) -> bool:
    if not error_message:
        return False

    normalized = error_message.lower()
    return (
        "session file not found" in normalized
        or "session not found" in normalized
        or "no such session" in normalized
        or bool(re.search(r"\bsession\b.*\bnot found\b", normalized))
    )


def _resolve_part_timestamp(
    part: dict[str, object], fallback: int | None
) -> int | None:
    """Extract timestamp from part info."""
    time_info = part.get("time") or {}
    if isinstance(time_info, dict):
        for key in ("end", "start"):
            resolved = _to_milliseconds(time_info.get(key))
            if resolved is not None:
                return resolved

    state = part.get("state")
    if isinstance(state, dict):
        state_time = state.get("time") or {}
        if isinstance(state_time, dict):
            for key in ("end", "start"):
                resolved = _to_milliseconds(state_time.get(key))
                if resolved is not None:
                    return resolved

    resolved = _to_milliseconds(part.get("timestamp"))
    if resolved is not None:
        return resolved

    return fallback


def start_agent_run(key: str) -> AgentRun:
    run = AgentRun(key)
    with _state_lock:
        _active_runs.setdefault(key, set()).add(run)
    return run


def end_agent_run(run: AgentRun) -> None:
    with _state_lock:
        runs = _active_runs.get(run.key)
        if runs is None:
            return
        runs.discard(run)
        if not runs:
            _active_runs.pop(run.key, None)


def _runs_for(lock_key: str) -> list[AgentRun]:
    return [
        run for key in _get_related_keys(lock_key) for run in _active_runs.get(key, ())
    ]


def cancel_agent_message(lock_key: str) -> bool:
    """Cancel every run Made started for this chat; True if any was active."""
    with _state_lock:
        runs = [run for run in _runs_for(lock_key) if run.outcome is None]
    for run in runs:
        run.cancel.set()
        process = run.process
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                process.kill()
    return bool(runs)


def get_channel_status(lock_key: str) -> dict[str, object]:
    """Whether a CLI run started by this backend is still in flight."""
    with _state_lock:
        return {"running": bool(_runs_for(lock_key))}


def _get_registered_agent_executables() -> set[str]:
    executable_names = {
        cli_cls.main_executable_name().strip()
        for cli_cls in REGISTERED_AGENT_CLI_CLASSES
        if cli_cls.main_executable_name().strip()
    }
    return executable_names


def _read_running_agent_processes() -> list[dict[str, object]]:
    executable_names = _get_registered_agent_executables()
    if not executable_names:
        return []

    ps_output = subprocess.check_output(
        ["ps", "-eo", "pid=,ppid=,comm=,args="],
        text=True,
    )

    processes: list[dict[str, object]] = []
    for raw_line in ps_output.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        parts = line.split(maxsplit=3)
        if len(parts) < 4:
            continue

        try:
            pid = int(parts[0])
            ppid = int(parts[1])
        except ValueError:
            continue

        executable = os.path.basename(parts[2])
        args = parts[3]
        if executable not in executable_names:
            continue

        working_directory: str | None = None
        try:
            working_directory = os.readlink(f"/proc/{pid}/cwd")
        except OSError:
            working_directory = None

        processes.append(
            {
                "pid": pid,
                "ppid": ppid,
                "executable": executable,
                "command": args,
                "workingDirectory": working_directory,
            }
        )

    return sorted(processes, key=lambda item: int(item["pid"]))


def list_running_agent_processes() -> list[dict[str, object]]:
    """List currently running agent CLI processes from the OS process table."""
    try:
        return _read_running_agent_processes()
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("Failed to inspect process table: %s", exc)
        return []


def _is_process_running_for_session(
    session_id: str,
    *,
    processes: list[dict[str, object]] | None = None,
) -> bool:
    """Check whether an agent CLI process with the given session_id is running."""
    running_processes = (
        processes if processes is not None else list_running_agent_processes()
    )
    for proc in running_processes:
        command = proc.get("command", "")
        if isinstance(command, str) and session_id in command:
            return True
    return False


def terminate_agent_process(pid: int) -> bool:
    """Terminate a running agent process by PID."""
    running_processes = {proc["pid"] for proc in list_running_agent_processes()}
    if pid not in running_processes:
        return False

    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return False
    return True


def _get_working_directory(channel: str) -> Path:
    """Determine the working directory based on the channel context."""
    if channel.startswith("task:"):
        tasks_dir = ensure_directory(get_made_directory() / "tasks")
        logger.info(
            "Resolved agent working directory to tasks directory (channel: %s, cwd: %s)",
            channel,
            tasks_dir,
        )
        return tasks_dir

    # For repository chats, run opencode in the repository directory
    if not channel.startswith("knowledge:") and not channel.startswith("constitution:"):
        workspace = get_workspace_home()
        repo_path = workspace / channel
        if repo_path.exists() and repo_path.is_dir():
            logger.info(
                "Resolved agent working directory to repository path (channel: %s, cwd: %s)",
                channel,
                repo_path,
            )
            return repo_path
        logger.warning(
            "Repository channel did not resolve to an existing directory; falling back to backend directory (channel: %s, candidate: %s, cwd: %s)",
            channel,
            repo_path,
            Path(__file__).parent,
        )
        return Path(__file__).parent

    made_dir = get_made_directory()

    if channel.startswith("knowledge:"):
        knowledge_dir = ensure_directory(made_dir / "knowledge")
        logger.info(
            "Resolved agent working directory to knowledge directory (channel: %s, cwd: %s)",
            channel,
            knowledge_dir,
        )
        return knowledge_dir

    # For constitution chats, default to the constitutions directory inside .made
    constitutions_dir = ensure_directory(made_dir / "constitutions")
    logger.info(
        "Resolved agent working directory to constitutions directory (channel: %s, cwd: %s)",
        channel,
        constitutions_dir,
    )
    return constitutions_dir


def export_chat_history(
    session_id: str | None,
    start_timestamp: int | float | str | None = None,
    channel: str | None = None,
) -> dict[str, object]:
    if not session_id:
        raise ValueError("Session ID is required")

    # Convert start_timestamp to milliseconds if provided
    normalized_start = None
    if start_timestamp is not None:
        try:
            normalized_start = int(float(start_timestamp))
        except (TypeError, ValueError):
            pass

    working_dir = _get_working_directory(channel) if channel else None

    logger.info(
        "Exporting chat history (channel: %s, session: %s, start: %s)",
        channel or "<unspecified>",
        session_id,
        normalized_start,
    )

    # Use typed interface
    agent_cli = get_agent_cli(working_dir)
    start_time = time.monotonic()
    result = agent_cli.export_session(session_id, working_dir)
    duration_seconds = time.monotonic() - start_time
    logger.info(
        "Agent CLI export completed (channel: %s, session: %s, duration=%.3fs)",
        channel or "<unspecified>",
        session_id,
        duration_seconds,
    )

    if not result.success:
        if result.error_code == SessionDirectoryMismatchError.code:
            raise SessionDirectoryMismatchError()
        if result.error_code == "session_not_found" or (
            result.history_mode != "snapshot"
            and _is_missing_session_error(result.error_message)
        ):
            logger.warning(
                "Chat history requested for unknown session (channel: %s, session: %s); returning empty history",
                channel or "<unspecified>",
                session_id,
            )
            response: dict[str, object] = {"sessionId": session_id, "messages": []}
            if result.history_mode:
                response["historyMode"] = result.history_mode
            if channel:
                lock_key = session_id if session_id else channel
                status = get_channel_status(lock_key)
                response["processing"] = status["running"]
                response["startedAt"] = None
            return response

        logger.error(
            "Exporting chat history failed (channel: %s, session: %s)",
            channel or "<unspecified>",
            session_id,
        )
        safe_error = (result.error_message or "").lower()
        if "command not found" in safe_error:
            raise FileNotFoundError("Agent CLI command is not installed or unavailable")
        if (
            "opencode service recovery" in safe_error
            or "opencode local service" in safe_error
        ):
            raise RuntimeError("OpenCode history service is unavailable")
        if "endpoint" in safe_error:
            raise RuntimeError("History service endpoint is unavailable")
        raise RuntimeError("Failed to export session history")

    # Filter messages by start timestamp if provided
    filtered_messages = []
    for message in result.messages:
        if (
            result.history_mode != "snapshot"
            and normalized_start is not None
            and message.timestamp is not None
        ):
            if message.timestamp < normalized_start:
                continue
        filtered_messages.append(message.to_frontend_format())

    response: dict[str, object] = {
        "sessionId": session_id,
        "messages": filtered_messages,
    }
    if result.history_mode:
        response["historyMode"] = result.history_mode
    if result.history_reduced:
        response["historyReduced"] = True
    if channel:
        lock_key = session_id if session_id else channel
        status = get_channel_status(lock_key)
        response["processing"] = status["running"]
        response["startedAt"] = None
    return response


def list_chat_sessions(
    channel: str | None = None, limit: int = 10
) -> list[dict[str, object]]:
    working_dir = _get_working_directory(channel) if channel else None
    logger.info(
        "Listing chat sessions (channel: %s, limit: %s)",
        channel or "<unspecified>",
        limit,
    )

    agent_cli = get_agent_cli(working_dir)
    start_time = time.monotonic()
    result = agent_cli.list_sessions(working_dir)
    duration_seconds = time.monotonic() - start_time
    logger.info(
        "Agent CLI list sessions completed (channel: %s, duration=%.3fs)",
        channel or "<unspecified>",
        duration_seconds,
    )

    if not result.success:
        logger.error(
            "Listing chat sessions failed (channel: %s, cwd: %s): %s",
            channel or "<unspecified>",
            working_dir,
            result.error_message,
        )
        if "command not found" in (result.error_message or ""):
            raise FileNotFoundError(result.error_message)
        raise RuntimeError(result.error_message or "Failed to list sessions")

    limited_sessions = result.sessions[:limit]
    return [session.to_frontend_format() for session in limited_sessions]


def list_chat_child_sessions(
    channel: str | None = None, limit: int = 50
) -> list[dict[str, object]]:
    working_dir = _get_working_directory(channel) if channel else None
    agent_cli = get_agent_cli(working_dir)
    list_children = getattr(agent_cli, "list_child_sessions", None)
    if not callable(list_children):
        return []

    bounded_limit = max(0, min(limit, 50))
    result = list_children(working_dir, bounded_limit)
    if not result.success:
        logger.error(
            "Listing child sessions failed (channel: %s, cwd: %s)",
            channel or "<unspecified>",
            working_dir,
        )
        raise RuntimeError("Failed to list child sessions")
    return [session.to_frontend_format() for session in result.sessions[:bounded_limit]]


def list_agents(repository_name: str | None = None) -> list[dict[str, object]]:
    """List available agents with in-memory caching (60s TTL)."""
    cache_key = repository_name or "__workspace__"
    now = time.monotonic()

    if cache_key in _AGENTS_CACHE:
        entry = _AGENTS_CACHE[cache_key]
        if now - entry["timestamp"] < _CACHE_TTL_SECONDS:
            logger.debug("Returning cached agents for '%s'", cache_key)
            return entry["data"]

    result = _list_agents_uncached(repository_name)
    _AGENTS_CACHE[cache_key] = {"data": result, "timestamp": now}
    return result


def _list_agents_uncached(
    repository_name: str | None = None,
) -> list[dict[str, object]]:
    logger.info(
        "Listing available %s agents (repository: %s)",
        AGENT_CLI.cli_name,
        repository_name or "<workspace>",
    )

    workspace_home = get_workspace_home()
    if repository_name:
        repository_path = workspace_home / repository_name
        if not repository_path.exists() or not repository_path.is_dir():
            raise FileNotFoundError(f"Repository '{repository_name}' not found")
        list_cwd = repository_path
    else:
        list_cwd = (
            workspace_home
            if workspace_home.exists() and workspace_home.is_dir()
            else None
        )

    agent_cli = get_agent_cli(list_cwd)
    start_time = time.monotonic()
    result = agent_cli.list_agents(cwd=list_cwd)
    duration_seconds = time.monotonic() - start_time
    logger.info("Agent CLI list agents completed (duration=%.3fs)", duration_seconds)

    if not result.success:
        logger.error("Listing agents failed: %s", result.error_message)
        if "command not found" in (result.error_message or ""):
            raise FileNotFoundError(result.error_message)
        raise RuntimeError(result.error_message or "Failed to list agents")

    return [agent.to_frontend_format() for agent in result.agents]


# Legacy parsing functions for backward compatibility with tests


def _parse_agent_list(output: str) -> list[dict[str, object]]:
    """Legacy agent list parsing for backward compatibility with tests."""
    import re

    AGENT_ROW_PATTERN = re.compile(r"^(?P<name>\S+)\s+\((?P<kind>[^)]+)\)\s*$")

    agents: list[dict[str, object]] = []
    current_agent: dict[str, object] | None = None

    for line in output.splitlines():
        stripped = line.strip()
        if not stripped:
            continue

        match = AGENT_ROW_PATTERN.match(stripped)
        if match:
            current_agent = {
                "name": match.group("name"),
                "type": match.group("kind"),
                "details": [],
            }
            agents.append(current_agent)
            continue

        if current_agent is not None:
            details = current_agent.get("details")
            if isinstance(details, list):
                details.append(stripped)

    if not agents:
        logger.warning("No agents parsed from opencode output")
    return agents


def _result(
    message: str,
    session: str | None,
    response: str,
    outcome: str,
    *,
    processing: bool = False,
) -> dict[str, object]:
    return {
        "messageId": str(int(time.time() * 1000)),
        "sent": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "prompt": message,
        "response": response,
        "sessionId": session,
        "processing": processing,
        "outcome": outcome,
    }


def _agent_error_for_log(error: str, prompt: str) -> str:
    """Keep CLI error diagnostics bounded and redact common credential forms."""
    if prompt:
        error = error.replace(prompt, "[redacted prompt]")
    # CLI stderr can include credentials inherited from the backend environment.
    for name, value in os.environ.items():
        if value and re.search(r"TOKEN|SECRET|PASSWORD|API_?KEY", name, re.I):
            error = error.replace(value, "[redacted]")
    error = re.sub(
        r"(?i)(\bBearer\s+)\S+", r"\1[redacted]", error
    )
    error = re.sub(
        r"""(?i)(["']?\b(?:api[_-]?key|token|secret|password)["']?\s*[:=]\s*)(?:"[^"]*"|'[^']*'|[^\s,;]+)""",
        r"\1[redacted]",
        error,
    )
    return error[:2000] + ("..." if len(error) > 2000 else "")


def send_agent_message(
    channel: str,
    message: str,
    session_id: str | None = None,
    agent: str | None = None,
    model: str | None = None,
):
    """Run the agent CLI. Overlapping messages are left to the CLI to queue."""
    lock_key = session_id if session_id else channel
    run = start_agent_run(lock_key)
    working_dir = None
    active_session = session_id
    try:
        if run.cancel.is_set():
            run.outcome = "cancelled"
            return _result(
                message,
                _conversation_sessions.get(lock_key),
                "Agent request cancelled.",
                "cancelled",
            )
        working_dir = _get_working_directory(channel)
        with _state_lock:
            if session_id:
                _conversation_sessions[lock_key] = session_id
            else:
                _conversation_sessions.pop(lock_key, None)
        agent_cli = get_agent_cli(working_dir)
        start_time = time.monotonic()
        resolved_model = model if model and model != "default" else None

        def on_process(process: subprocess.Popen[str]) -> None:
            run.process = process
            if run.cancel.is_set() and process.poll() is None:
                process.terminate()

        result = agent_cli.run_agent(
            message,
            active_session,
            agent,
            resolved_model,
            working_dir,
            cancel_event=run.cancel,
            on_process=on_process,
        )
        logger.info(
            "Agent CLI run completed (channel: %s, session: %s, duration=%.3fs)",
            channel,
            active_session,
            time.monotonic() - start_time,
        )
        run.outcome = (
            "cancelled"
            if run.cancel.is_set()
            else "succeeded"
            if result.success
            else "failed"
        )
        if run.outcome != "succeeded":
            error_message = result.error_message or "Command failed with no output"
            if run.outcome == "cancelled":
                logger.info(
                    "Agent command cancelled (channel=%s, session=%s)",
                    channel,
                    active_session,
                )
            else:
                logger.error(
                    "Agent command failed "
                    "(cli=%s, channel=%s, session=%s, model=%s, cwd=%s, exit_code=%s): %r",
                    agent_cli.cli_name,
                    channel,
                    active_session,
                    resolved_model or "default",
                    working_dir,
                    run.process.returncode if run.process is not None else None,
                    _agent_error_for_log(error_message, message),
                )
            return _result(
                message,
                _conversation_sessions.get(lock_key),
                error_message,
                run.outcome,
            )
        if result.session_id:
            with _state_lock:
                _conversation_sessions[lock_key] = result.session_id
            active_session = result.session_id
        _save_conversation_sessions()
        return _result(
            message, active_session, "Processing...", "succeeded", processing=True
        )
    except FileNotFoundError:
        run.outcome = "failed"
        logger.error("Agent command not found for channel %s", channel)
        return _result(
            message,
            None,
            get_agent_cli(working_dir).missing_command_error(),
            "failed",
        )
    except Exception as e:
        run.outcome = "failed"
        logger.error(
            "Unexpected error sending agent message (channel=%s, session=%s): %s: %r",
            channel,
            active_session,
            type(e).__name__,
            _agent_error_for_log(str(e), message),
        )
        return _result(
            message,
            _conversation_sessions.get(lock_key),
            f"Error: {str(e)}",
            "failed",
        )
    finally:
        end_agent_run(run)
