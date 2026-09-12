import { useCallback, useEffect, useState } from "react";
import { Copy, RefreshCw, Search, Terminal } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { api } from "@/lib/api";
import type { ClaimSummary, Member } from "@/lib/contracts";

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
  claims,
  refreshVersion,
  onTaskSelect,
}: {
  members: Member[];
  claims: ClaimSummary[];
  refreshVersion: number;
  onTaskSelect: (taskId: string) => void;
}) {
  const [sessions, setSessions] = useState<WorkSession[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<
    "all" | "recent" | "unknown" | "not-connected"
  >("all");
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
  }, [refresh, refreshVersion]);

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

  const normalizedQuery = query.trim().toLowerCase();
  const rows = members
    .map((member) => {
      const claim = claims.find((item) => item.member_id === member.id);
      const session =
        claim?.activity ??
        sessions.find((item) => item.member_id === member.id);
      const unknown = Boolean(error) || session?.freshness === "unknown";
      const statusKey = session
        ? unknown
          ? "unknown"
          : "recent"
        : "not-connected";
      return { member, session, statusKey, claim };
    })
    .filter(
      ({ member, session, statusKey, claim }) =>
        (statusFilter === "all" || statusFilter === statusKey) &&
        (!normalizedQuery ||
          member.name.toLowerCase().includes(normalizedQuery) ||
          claim?.task.title.toLowerCase().includes(normalizedQuery) ||
          claim?.task.linear_identifier
            .toLowerCase()
            .includes(normalizedQuery) ||
          session?.summary.toLowerCase().includes(normalizedQuery) ||
          session?.label.toLowerCase().includes(normalizedQuery)),
    );

  return (
    <section
      className="connections-section"
      aria-labelledby="connections-heading"
    >
      <div className="section-header">
        <div>
          <h2 id="connections-heading">Work sessions</h2>
          <p className="field-help">
            Last reported activity. This does not indicate live execution.
          </p>
        </div>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Refresh work sessions"
          onClick={refresh}
        >
          <RefreshCw size={14} />
        </Button>
      </div>
      <div className="table-toolbar">
        <label className="table-search">
          <Search size={15} aria-hidden="true" />
          <span className="sr-only">Search activity</span>
          <Input
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search activity"
          />
        </label>
        <Select
          value={statusFilter}
          onValueChange={(value) =>
            setStatusFilter(
              value as "all" | "recent" | "unknown" | "not-connected",
            )
          }
        >
          <SelectTrigger aria-label="Filter activity by status">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All statuses</SelectItem>
            <SelectItem value="recent">Recent report</SelectItem>
            <SelectItem value="unknown">Unknown</SelectItem>
            <SelectItem value="not-connected">Not connected</SelectItem>
          </SelectContent>
        </Select>
      </div>
      {loading ? (
        <p role="status" className="field-help">
          Loading work sessions…
        </p>
      ) : (
        <div className="data-table sessions-table">
          <Table aria-label="Work sessions">
            <TableHeader>
              <TableRow>
                <TableHead>Member</TableHead>
                <TableHead>Task / activity</TableHead>
                <TableHead>Context</TableHead>
                <TableHead>Status</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map(({ member, session, statusKey, claim }) => {
                const status =
                  statusKey === "recent"
                    ? "Recent report"
                    : statusKey === "unknown"
                      ? "Unknown"
                      : "Not connected";
                const statusClass =
                  statusKey === "not-connected"
                    ? "status-idle"
                    : `status-${statusKey}`;

                return (
                  <TableRow key={member.id}>
                    <TableCell className="session-member">
                      {member.name}
                    </TableCell>
                    <TableCell className="session-activity">
                      {claim && (
                        <Button
                          variant="ghost"
                          className="task-link"
                          onClick={() => onTaskSelect(claim.task.id)}
                        >
                          <span>{claim.task.linear_identifier}</span>
                          {claim.task.title}
                        </Button>
                      )}
                      <strong>
                        {session
                          ? session.summary
                          : "No work session reported yet."}
                      </strong>
                      {session && <span>{session.label}</span>}
                      {session ? (
                        <time dateTime={session.last_reported_at}>
                          {new Date(session.last_reported_at).toLocaleString()}
                        </time>
                      ) : (
                        <span className="muted">—</span>
                      )}
                    </TableCell>
                    <TableCell>
                      {claim ? (
                        <Button
                          variant="ghost"
                          className="context-link"
                          onClick={() => onTaskSelect(claim.task.id)}
                        >
                          <span>Revision {claim.context.revision}</span>
                          <Badge
                            variant="outline"
                            className={`status-pill ${
                              claim.acknowledged_context_revision
                                ? "status-joined"
                                : "status-unknown"
                            }`}
                          >
                            {claim.acknowledged_context_revision
                              ? "Acknowledged"
                              : "Pending"}
                          </Badge>
                        </Button>
                      ) : (
                        <span className="muted">—</span>
                      )}
                    </TableCell>
                    <TableCell>
                      <Badge
                        variant="outline"
                        className={`status-pill ${statusClass}`}
                      >
                        {status}
                      </Badge>
                    </TableCell>
                  </TableRow>
                );
              })}
              {rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={4} className="empty-table-cell">
                    No activity matches your search and filter.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
          <p className="table-scroll-hint">
            Scroll horizontally for report details
          </p>
        </div>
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
    </section>
  );
}

export function ConnectCodex() {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const commands = `uv run python -m backend.connector login --server "${location.origin}"\ncodex mcp add team-workspace -- uv --directory "$PWD" run python -m backend.connector serve --server "${location.origin}"`;

  return (
    <>
      <Button
        variant="secondary"
        size="sm"
        onClick={() => {
          setOpen(true);
          setCopied(false);
        }}
      >
        <Terminal size={14} />
        Connect Codex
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
    </>
  );
}
