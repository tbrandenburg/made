import { useEffect, useState } from "react";
import { usePersistentString } from "../hooks/usePersistentString";
import { Panel } from "./Panel";

export function WebBrowserTab({ repository }: { repository: string }) {
  const storage = `made:web-preview:${repository}`;
  const [source, setSource] = usePersistentString(`${storage}:source`, "files");
  const [port, setPort] = usePersistentString(`${storage}:port`, "");
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  const base = `/api/repositories/${encodeURIComponent(repository)}`;
  const activePort = source === "server" ? port : null;
  const validPort =
    /^[0-9]{1,5}$/.test(draft) && Number(draft) >= 1 && Number(draft) <= 65535;

  useEffect(() => {
    if (!activePort) return;
    const controller = new AbortController();
    fetch(`${base}/web-preview/${activePort}`, {
      signal: controller.signal,
    })
      .then(async (response) => {
        const data = await response.json();
        if (!response.ok) {
          throw new Error(data.detail || "Cannot open local server.");
        }
        if (!controller.signal.aborted) setUrl(data.url);
      })
      .catch((cause: unknown) => {
        if (!controller.signal.aborted) {
          setError(
            cause instanceof Error
              ? cause.message
              : "Cannot open local server.",
          );
        }
      });
    return () => controller.abort();
  }, [activePort, base, refresh]);

  const reset = () => {
    setUrl("");
    setError("");
  };

  const reload = () => {
    reset();
    setRefresh((value) => value + 1);
  };

  return (
    <Panel title="Repository Web Preview">
      <div className="button-bar">
        <select
          aria-label="Preview source"
          value={editing ? "manual" : activePort ? "server" : "files"}
          onChange={(event) => {
            const next = event.target.value;
            if (next === "manual") {
              setDraft(port || "");
              setEditing(true);
              return;
            }
            setEditing(false);
            if (next !== source) {
              reset();
              setSource(next);
            }
          }}
        >
          <option value="files">Repository files</option>
          {port && <option value="server">localhost:{port}</option>}
          <option value="manual">Enter port…</option>
        </select>
        <button type="button" className="secondary" onClick={reload}>
          Refresh
        </button>
      </div>
      {editing && (
        <form
          className="button-bar"
          onSubmit={(event) => {
            event.preventDefault();
            if (!validPort) return;
            reset();
            setPort(String(Number(draft)));
            setSource("server");
            setEditing(false);
            setRefresh((value) => value + 1);
          }}
        >
          <label>
            http://localhost:
            <input
              aria-label="Local server port"
              inputMode="numeric"
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
            />
          </label>
          <button type="submit" className="primary" disabled={!validPort}>
            Open
          </button>
          <button
            type="button"
            className="secondary"
            onClick={() => setEditing(false)}
          >
            Cancel
          </button>
        </form>
      )}
      {activePort && error && <div role="alert">{error}</div>}
      {activePort && !url && !error && <p>Connecting to localhost:{port}…</p>}
      {(!activePort || url) && (
        <iframe
          key={`${activePort || "files"}:${refresh}`}
          src={activePort ? url : base + "/web"}
          sandbox={
            activePort
              ? "allow-scripts allow-forms allow-same-origin"
              : undefined
          }
          referrerPolicy={activePort ? "no-referrer" : undefined}
          style={{
            border: "1px solid var(--border)",
            borderRadius: "10px",
            height: "70vh",
            width: "100%",
          }}
          title="Repository web browser"
        />
      )}
    </Panel>
  );
}
