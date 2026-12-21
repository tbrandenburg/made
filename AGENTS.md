# AGENTS.md

## Purpose
This file provides guidance for Codex Cloud (an agent in the cloud) on how to correctly build, run, and preview this Python/React application.

## Project Information

* packages/pybackend/: Python backend (FastAPI)
* packages/frontend/: NodeJS frontend (React + Vite)

## Constitution and guidelines

### Mandatory constitution

These rules overwrite all other rules, even in case of conflict with the experts:

- Follow KISS principle - do not overengineer. Simplicity stays and wins!
- Follow DRY principle - do not repeat yourself and structure code modularly
- Always test the main or user-facing functionality: keep tests simple, high-value, and maintainable — prefer acceptance/system tests over microtests, avoid overtesting, and follow the Testing Pyramid and KISS principles
- **NEVER shutdown or interrupt development servers running on standard ports (3000, 5173) when working within the made workspace** — these are critical for the development workflow

### General Guidelines

These are rules which should guide you, but can be overwritten by experts or programming language specifics:

- Write markdown file stem names in capital letters like README.md or MY_EXPLANATION.md
- Whenever you can not test because of technical reasons, review much deeper instead by performing additional web searches for getting latest specifications and examples until the solution meets state-of-the-art and common understanding
- Make web apps experienceable by running them (e.g. `npm run dev` or `uv run ...`)

### Testing guideline

This guide outlines the minimal test levels absolutely required for **Python FastAPI** backend and **React** frontend.
Follow this mandatory guideline even if not instructed.
Focus on lightweight, fast feedback — only essential tests are included.
- Before pushing changes, run `make qa-quick` from repository root and address any failures.
- For faster feedback during development, use scoped targets:
  - `make test-frontend FILE=src/path/to/file.test.tsx [NAME=pattern]` — run a single frontend test file
  - `make test-backend FILE=tests/unit/test_foo.py [NAME=pattern]` — run a single backend test file
  - `make qa-quick-frontend` — lint + frontend tests only
  - `make qa-quick-backend` — ruff + backend unit tests only
  - `make qa-quick-changed` — auto-detects changed package and runs only that package's QA

#### Anti regression-oracle guardrails (mandatory)

- Never derive an expected value by calling the function under test.
- Every test must have ≥ 2 behavioral assertions that would fail if the logic were wrong.
- Never mock a dependency unless mocking is the explicit subject of the test.

### Pre-push quality gate (mandatory)

A git `pre-push` hook is stored in `scripts/hooks/pre-push` and installed by `make install`.
It runs `make qa-quick` (lint + format + unit-test) automatically before every `git push`.

- **Never bypass this hook** (`--no-verify`) unless CI is explicitly broken and you are pushing a hotfix.
- If the hook is missing after a fresh clone, run `make install` or `make install-hooks` to restore it.
- When adding new linting rules, ensure they pass locally via `make lint` before committing.

### CI/CD Note for Backend Pytest
- If CI runs `python -m pytest packages/pybackend/tests/unit` directly, install backend dependencies first (e.g., `cd packages/pybackend && uv sync` or `python -m pip install -e packages/pybackend`) to avoid missing-import collection errors.
- If CI runs `python -m pytest` outside the `uv` environment, dependencies like `fastapi` can be missing. Prefer running tests with `uv run` (for example: `uv run --project packages/pybackend python -m pytest packages/pybackend/tests/unit`) or activate the `.venv` created by `uv sync` before executing pytest.

### ⚙️ Frontend Testing Checklist
- [ ] **Unit Tests** — Cover core React components and utilities.
- [ ] **Integration Tests** — Check that essential API calls work.
- [ ] **System Tests** — Test main user flows with Playwright
- [ ] **Smoke Tests** — Confirm app starts

### 🐳 Dockerized Testing Checklist
*Note: Use these tests only if you plan to containerize the application with Docker.*
- [ ] **Component Tests** — Ensure each container builds and starts without errors.  
- [ ] **Smoke Tests** — Run full stack with `docker-compose up --build -d`.  
- [ ] **Smoke Tests** — Verify containers are healthy (`docker ps` or `docker-compose ps`).  
- [ ] **Smoke Tests** — Check main endpoints respond (`curl http://localhost:3000/health`).  
- [ ] **Smoke Tests** — Stop stack cleanly with `docker-compose down`.

## Environment Setup
- Use **Python 3.12 or newer** for the backend.
- Use **Node.js 18 or newer** for the frontend.
- Run `npm install` to install frontend dependencies.
- Run `cd packages/pybackend && uv sync` to install backend dependencies.
- **Run `make install` (preferred) — installs all dependencies AND sets up the pre-push git hook.**
- Ensure the environment variable `PORT` is respected (default: `3000`).
- The app must listen on `0.0.0.0` (not `localhost`) to enable public preview.
- The vite configuration has to be set up for allowing following remote hosts for previews (allowedHosts): .ngrok-free.dev, .ngrok.io, .ngrok.app

## Build & Run Instructions
1. **Install dependencies**
   ```bash
   # Install all dependencies and git hooks (recommended)
   make install

   # Or manually:
   # Frontend dependencies
   npm install
   
   # Backend dependencies  
   cd packages/pybackend && uv sync
   ```

2. **Start the servers**
   ```bash
   # Start both services (recommended)
   make run
   
   # Or start individually:
   # Backend: cd packages/pybackend && uv run uvicorn app:app --host 0.0.0.0 --port 3000
   # Frontend: npm run dev:frontend
   ```

3. **Confirm the servers are ready**
   The backend should log:
   ```
   INFO: Uvicorn running on http://0.0.0.0:3000
   ```
   The frontend should log:
   ```
    Local: https://localhost:5173/
   ```
   This signals that the preview is ready to be exposed.

## Preview Configuration
- The preview must expose **port 3000**.
- Wait for the app to start successfully before generating the preview link.
- If preview generation fails, print logs to diagnose issues (e.g., build errors or port conflicts).

## Troubleshooting
- Ensure Python 3.12+ is installed for the backend.
- Ensure Node.js dependencies are properly declared in `packages/frontend/package.json`.
- Ensure Python dependencies are properly declared in `packages/pybackend/pyproject.toml`.
- Avoid interactive prompts during startup commands.
- For Python backend issues, check that `uv` is installed and `packages/pybackend/.venv` exists.
- For frontend production mode:
  ```bash
  npm run build:frontend && npm run preview:frontend
  ```

## Notes
- Codex Cloud sandboxes may time out; ensure startup completes promptly.
- Keep build output small and dependencies clean to reduce setup time.
- Always test locally before expecting preview success.

## Lessons Learned

- 2026-10-30: Pitfall: A packaging fixture omitted the repository-root `.gitignore`, so its leak reproduction did not match checkout builds. Prevention: preserve VCS context and inspect fresh wheel/sdist member names with synthetic sentinels.
- 2026-10-30: Pitfall: A deadline test's generic exception assertion passed for malformed fixture data, not timeout cancellation. Prevention: use a valid delayed response and assert phase, deadline, traffic, and cleanup.
- 2026-10-27: Pitfall: Cancellation and successful completion could both acknowledge winning the same request. Prevention: Commit terminal outcomes under the admission lock, resolve aliases consistently, and verify competing transitions with deterministic barrier tests.
- 2026-10-26: Pitfall: Subprocess deadline tests expired during coverage-instrumented startup without exercising HTTP. Prevention: Validate timing tests under coverage, allow process-startup headroom, and assert the fixture received the intended traffic.
- 2026-10-26: Pitfall: A page-wide numeric locator matched explanatory text before retry completion. Prevention: Scope loading assertions to the target metric and await its exact final value before asserting request counts.
- 2026-10-26: Pitfall: Playwright dependencies existed but their matching browser binary was missing. Prevention: Run `npx playwright install chromium` before browser validation after dependency installation or upgrades; do not assume another checkout's browser cache matches.
- 2026-10-24: Pitfall: Bounded network reads still permitted long synchronous parsing under coverage. Prevention: Bound CPU work independently and check deadlines between small cooperative batches; do not rely on I/O chunk limits.
- 2026-10-24: Pitfall: `shell=False` does not prevent a build tool from evaluating variable values. Prevention: check the target CLI's expansion semantics, escape interpreter-specific syntax, and verify literal metacharacters with real-process tests.
- 2026-10-17: Pitfall: Transport migrations left database-only fixtures reading an inherited live service. Prevention: Give transport tests explicit isolated service discovery and production-shaped HTTP fixtures; verify both missing-endpoint and genuine missing-session errors before accepting empty-history behavior.
- 2026-06-29: `_processing_channels` cleanup in `agent_service.py` is deferred to polling — any code path that skips polling can leave stale lock keys. Prevention: always verify cleanup happens on the write path (success path of `send_agent_message`), not only on the read path (`get_channel_status`). When adding new async state, ask "what cleans this up if the reader never arrives?"
- 2026-06-29: In parallel subagent workflows, group all changes to a single high-contention file (e.g. `agent_service.py`) under one subagent. Splitting them across agents on the same branch always risks merge conflicts. Frontend and backend can safely run in parallel as they share no files.
- 2026-07-18: Do not assume parallel CLI implementations share parser helpers. Before wiring a success path to an existing parser, verify the target class defines it and test reasoning, text, and tool JSON parts.
- 2026-06-29: When frontend error detection relies on HTTP status codes, ensure the API layer actually preserves and exposes them. A plain `throw new Error(body)` discards status; a typed `HttpError` with a `status` field is the correct pattern.
- 2026-06-29: PID-alive is not the same as agent-busy. For persistent session processes (e.g. opencode run -s <session>), the process stays alive between messages. The channel lock must be released on the success path of `send_agent_message`, not deferred to polling. Rule: every code path that acquires a lock must release it — success, error, and cancel.
- 2026-06-29: Status endpoints must not infer request state from OS process existence. Heuristic fallbacks (ps scan, registry-only PID check) that re-populate lock state on every poll cause perpetual false-busy. The explicit in-memory lock is the single source of truth; startup initialization handles crash recovery. Never add "last resort" OS inference to a status check.
- 2026-06-30: `useState` with object values bypasses React's Object.is bailout. If a component passes an inline object literal as a prop/callback (recreated every render) and the hook calls `setState({ ... })` with a new object — even when logically unchanged — React re-renders, which recreates the inline object, which triggers the effect again: infinite loop. Prevention: use functional update form `setState(prev => prev.field === X ? prev : newValue)` everywhere object state is set. This returns the same reference when unchanged, enabling React's bailout.
- 2026-06-30: When moving a class to a new module, grep ALL test directories (unit AND integration) for the old import before committing. `make qa-quick` only covers `tests/unit/` — integration tests are invisible to the local pre-push gate and can silently break CI. Prevention: after any module rename/move, run `grep -r "from <old_module> import" tests/` to find all stale imports across every test subdirectory.
- 2026-07-18: Full backend pytest includes integration tests that invoke external agent CLIs and can fail or exceed a short local timeout even when unit/system coverage is green. Prevention: run the complete suite with a realistic timeout, then report external-CLI failures separately from scoped regression results.
- 2026-08-03: Adopting a third-party PyPI dependency (e.g. `flowsh-cli`) can silently force a `requires-python` bump on the whole package (`uv sync` fails to resolve otherwise) — this is easy to miss when only checking `make qa-quick-backend` locally on a newer interpreter. Prevention: after adding any new backend dependency, check its own `requires-python`/classifiers before pinning a version, and grep CI workflow files for a pinned Python version to confirm compatibility before merging.
- 2026-08-03: `uv export --frozen | pip-audit -r /dev/stdin` fails with uv 0.9.9 because `uv export` emits an editable requirement (`-e .`) for the local package alongside hash-pinned dependencies, and pip refuses editable+`--require-hashes` combinations. Prevention: always add `--no-hashes` to `uv export` when piping into `pip-audit` (`uv export --frozen --no-hashes | uv run --with pip-audit -- pip-audit -r /dev/stdin`); verify this on an unmodified branch first before assuming a dependency change caused an audit-command failure.
- 2026-08-03: `npm audit fix --force`'s suggested version can be a downgrade relative to a version bump made earlier for a different CVE, silently reintroducing the first vulnerability while "fixing" a newer one (seen with `react-router-dom`: audit suggested `7.11.0` to fix a new advisory, but `7.18.2` was required to fix two prior CVEs). Prevention: before applying any `npm audit fix`/`--force` suggestion, diff the proposed version against versions required by other currently-tracked security fixes/issues, not just the one advisory being addressed.
- 2026-08-05: Git sets `GIT_DIR`/`GIT_WORK_TREE`/`GIT_INDEX_FILE` in the environment when invoking hooks (e.g. `pre-push`). If a hook script runs test suites without unsetting these, any subprocess `git init`/`git commit` call inside a test fixture (even one using `cwd=tmp_path`) ignores `cwd` and mutates the *real* repository instead — observed as a stray commit, a truncated `README.md`, and an invalid `core.bare=true` config that broke git entirely. Prevention: any hook or CI script that shells out to test suites which themselves shell out to `git` must `unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES` first. If this happens, recover immediately with `git reflog` + `git reset --hard <last known good commit>` and manually strip any injected `bare`/`worktree` lines from `.git/config` before doing anything else.
- 2026-09-26: Pitfall: A v2 SQLite fixture copied normalized v1 message fields and let incompatible history queries pass. Prevention: model fixtures on the real v2 DDL and stored JSON, then verify them against a v2-created session before trusting adapter tests.
- 2026-10-13: Pitfall: A combined QA target called a root test script that only echoed instructions, silently skipping frontend tests. Prevention: inspect the invoked scripts and verify actual runner summaries; run workspace tests explicitly when delegation is absent.
- 2026-10-13: Pitfall: Failed mock-call assertions expanded inherited subprocess environments containing credentials. Prevention: use synthetic environments for launch assertions; never print or publish inherited environment dictionaries.
- 2026-10-13: Pitfall: Browser-tool calls did not preserve script globals, and API requests lacked a base URL. Prevention: store diagnostic IDs and markers in tab-scoped storage; use absolute request URLs.
- 2026-10-13: Pitfall: Moving a tool session into a worktree removed project-local MCP tools. Prevention: verify tool availability after moving; keep the tool session at the original root and target isolated worktrees explicitly when necessary.
- 2026-12-21: Pitfall: An uncommitted local lockfile was mistaken for `origin/main`'s committed dependency state. Prevention: verify remote dependency claims with `git show origin/main:<path>`, not the working tree.
- 2026-12-21: Pitfall: Release ran from a dirty, stale checkout, and the pre-push hook auto-formatted files after commit; an inline `gh pr create --body "...`make x`..."` also executed the backticks. Prevention: `make release` now requires a clean tree at `origin/main`, QA only checks formatting (`make format` fixes it), and PR bodies go through `--body-file`.
