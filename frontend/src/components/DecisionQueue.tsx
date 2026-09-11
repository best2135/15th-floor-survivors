import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type FormEvent,
} from "react";
import { Check, Loader2, RefreshCw, Search } from "lucide-react";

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
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";

export type Decision = {
  id: string;
  kind: "scope" | "contract";
  status: "open" | "resolved";
  summary: string;
  evidence: string[];
  affected_tasks: { id: string; key: string; title: string }[];
  reported_by: { id: string; name: string };
  created_at: string;
  resolution: string | null;
  resolved_by: { id: string; name: string } | null;
  resolved_at: string | null;
};

export function DecisionQueue({
  coordinator,
  onTaskSelect,
}: {
  coordinator: boolean;
  onTaskSelect: (taskId: string) => void;
}) {
  const [decisions, setDecisions] = useState<Decision[]>([]);
  const [selected, setSelected] = useState<Decision | null>(null);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<"all" | "open" | "resolved">("open");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    try {
      setDecisions(await api<Decision[]>("/decisions"));
      setError("");
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const filtered = useMemo(() => {
    const search = query.trim().toLowerCase();
    return decisions.filter(
      (decision) =>
        (status === "all" || decision.status === status) &&
        (!search ||
          decision.summary.toLowerCase().includes(search) ||
          decision.reported_by.name.toLowerCase().includes(search) ||
          decision.affected_tasks.some(
            (task) =>
              task.key.toLowerCase().includes(search) ||
              task.title.toLowerCase().includes(search),
          )),
    );
  }, [decisions, query, status]);

  async function resolve(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected) return;
    setBusy(true);
    setError("");
    const resolution = String(
      new FormData(event.currentTarget).get("resolution") || "",
    );
    try {
      await api(`/decisions/${selected.id}/resolve`, "POST", { resolution });
      setSelected(null);
      await refresh();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="decision-page" aria-labelledby="decisions-heading">
      <div className="page-heading">
        <div>
          <h1 id="decisions-heading">Decision queue</h1>
          <p>Scope and contract questions waiting for human judgment.</p>
        </div>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Refresh decisions"
          onClick={refresh}
        >
          <RefreshCw size={15} />
        </Button>
      </div>
      <div className="table-toolbar">
        <label className="table-search">
          <Search size={15} aria-hidden="true" />
          <span className="sr-only">Search decisions</span>
          <Input
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search decisions"
          />
        </label>
        <Select
          value={status}
          onValueChange={(value) =>
            setStatus(value as "all" | "open" | "resolved")
          }
        >
          <SelectTrigger aria-label="Filter decisions by status">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All decisions</SelectItem>
            <SelectItem value="open">Open</SelectItem>
            <SelectItem value="resolved">Resolved</SelectItem>
          </SelectContent>
        </Select>
      </div>
      {loading ? (
        <div className="status" role="status">
          <Loader2 className="spin" /> Loading decisions…
        </div>
      ) : (
        <div className="data-table decision-table">
          <Table aria-label="Coordination decisions">
            <TableHeader>
              <TableRow>
                <TableHead>Question</TableHead>
                <TableHead>Affected work</TableHead>
                <TableHead>Reported by</TableHead>
                <TableHead>Status</TableHead>
                <TableHead aria-label="Actions" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {filtered.map((decision) => (
                <TableRow key={decision.id}>
                  <TableCell className="decision-question">
                    <Badge variant="outline" className="status-pill">
                      {decision.kind === "contract" ? "Contract" : "Scope"}
                    </Badge>
                    <strong>{decision.summary}</strong>
                    {decision.evidence.map((item) =>
                      item.startsWith("https://") ? (
                        <a
                          key={item}
                          href={item}
                          target="_blank"
                          rel="noreferrer"
                        >
                          {item}
                        </a>
                      ) : (
                        <span key={item}>{item}</span>
                      ),
                    )}
                    {decision.resolution && (
                      <span>Resolution: {decision.resolution}</span>
                    )}
                  </TableCell>
                  <TableCell className="affected-tasks">
                    {decision.affected_tasks.map((task) => (
                      <Button
                        key={task.id}
                        variant="ghost"
                        onClick={() => onTaskSelect(task.id)}
                      >
                        <span>{task.key}</span> {task.title}
                      </Button>
                    ))}
                  </TableCell>
                  <TableCell>
                    <strong>{decision.reported_by.name}</strong>
                    <time dateTime={decision.created_at}>
                      {new Date(decision.created_at).toLocaleString()}
                    </time>
                  </TableCell>
                  <TableCell>
                    <Badge
                      variant="outline"
                      className={`status-pill ${
                        decision.status === "open"
                          ? "status-unknown"
                          : "status-joined"
                      }`}
                    >
                      {decision.status === "open" ? "Open" : "Resolved"}
                    </Badge>
                  </TableCell>
                  <TableCell>
                    {coordinator && decision.status === "open" && (
                      <Button size="sm" onClick={() => setSelected(decision)}>
                        <Check size={14} /> Resolve
                      </Button>
                    )}
                  </TableCell>
                </TableRow>
              ))}
              {filtered.length === 0 && (
                <TableRow>
                  <TableCell colSpan={5} className="empty-table-cell">
                    No decisions match your search and filter.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
          <p className="table-scroll-hint">
            Scroll horizontally for decision details
          </p>
        </div>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <Dialog
        open={Boolean(selected)}
        onOpenChange={(open) => !open && setSelected(null)}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Resolve decision</DialogTitle>
            <DialogDescription>{selected?.summary}</DialogDescription>
          </DialogHeader>
          <form className="form-stack" onSubmit={resolve}>
            <label>
              Resolution
              <Textarea
                name="resolution"
                required
                minLength={1}
                maxLength={1000}
                autoFocus
              />
            </label>
            <Button type="submit" disabled={busy}>
              {busy && <Loader2 className="spin" />}
              Save resolution
            </Button>
          </form>
        </DialogContent>
      </Dialog>
    </section>
  );
}
