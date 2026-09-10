import { useCallback, useEffect, useState } from "react";
import { Copy, RefreshCw, Terminal } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { api } from "@/lib/api";

type WorkSession = {
  id: string;
  member_id: string;
  label: string;
  summary: string;
  last_reported_at: string;
  freshness: "recent" | "unknown";
};

export default function AgentConnections({
  members,
}: {
  members: { id: string; name: string }[];
}) {
  const [sessions, setSessions] = useState<WorkSession[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const commands = `uv run python -m backend.connector login --server "${location.origin}"\ncodex mcp add team-workspace -- uv --directory "$PWD" run python -m backend.connector serve --server "${location.origin}"`;

  const refresh = useCallback(async () => {
    try {
      setSessions(await api<WorkSession[]>("/work-sessions"));
      setError("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => {
      if (!document.hidden) void refresh();
    }, 30000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  async function revoke() {
    setBusy(true);
    try {
      await api("/agent-credentials", "DELETE");
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      className="connections-section"
      aria-labelledby="connections-heading"
    >
      <div className="section-header">
        <div>
          <h2 id="connections-heading">Work sessions</h2>
          <p className="field-help">
            Reported activity from your coding agents. Not a live connection
            indicator.
          </p>
        </div>
        <div className="heading-actions">
          <Button
            variant="ghost"
            size="icon"
            aria-label="Refresh work sessions"
            onClick={refresh}
          >
            <RefreshCw size={14} />
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              setOpen(true);
              setCopied(false);
            }}
          >
            <Terminal size={14} />
            Connect Codex
          </Button>
        </div>
      </div>
      {loading ? (
        <p role="status" className="field-help">
          Loading work sessions…
        </p>
      ) : (
        members.map((member) => {
          const session = sessions.find((s) => s.member_id === member.id);
          const unknown = error || session?.freshness === "unknown";
          return (
            <div className="connection-row" key={member.id}>
              <Terminal size={16} className="muted" />
              <div className="connection-person">
                <strong>{member.name}</strong>
                <p>
                  {session ? session.summary : "No work session reported yet."}
                </p>
                {session && (
                  <time dateTime={session.last_reported_at}>
                    Last report:{" "}
                    {new Date(session.last_reported_at).toLocaleString()} ·{" "}
                    {session.label}
                  </time>
                )}
              </div>
              <span
                className={`connection-status ${session && !unknown ? "reported" : ""}`}
              >
                {session
                  ? unknown
                    ? "Unknown"
                    : "Recent report"
                  : "Not connected"}
              </span>
            </div>
          );
        })
      )}
      {error && (
        <p className="error" role="alert">
          {error} Previously loaded reports may be out of date.
        </p>
      )}
      <Button
        className="revoke-access"
        variant="ghost"
        size="sm"
        disabled={busy}
        onClick={revoke}
      >
        Revoke my agent access
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="invite-dialog connector-dialog">
          <DialogHeader>
            <DialogTitle>Connect your Codex client</DialogTitle>
            <DialogDescription>
              Run these commands in PowerShell from your repository.
            </DialogDescription>
          </DialogHeader>
          <p className="field-help">
            First run <code>uv sync --locked</code>. The login command asks for
            your workspace email and password privately and stores agent access
            in Windows Credential Manager. Nothing is pasted into Codex chat.
          </p>
          <pre
            className="connection-commands"
            tabIndex={0}
            aria-label="Codex setup commands"
          >
            {commands}
          </pre>
          <Button
            variant="outline"
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(commands);
                setCopied(true);
              } catch {
                setCopied(false);
              }
            }}
          >
            <Copy size={14} />
            {copied ? "Copied" : "Copy commands"}
          </Button>
          <p className="field-help">
            Restart Codex, open a work session, and ask it to use{" "}
            <code>check_connection</code>. Use <code>report_activity</code> for
            meaningful updates. Your report appears here after refresh.
          </p>
          {location.protocol === "http:" && (
            <p className="field-help">
              This local address works only on this computer. Your teammates
              need a shared HTTPS workspace address.
            </p>
          )}
          <p className="field-help">
            Agent access expires in 30 days. Run login again to reconnect.
            Revoking access stops future reports; it does not stop local coding.
          </p>
        </DialogContent>
      </Dialog>
    </section>
  );
}
