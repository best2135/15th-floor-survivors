import {
  ExternalLink,
  FolderGit2,
  GitBranch,
  GitPullRequest,
  Loader2,
  RefreshCw,
} from "lucide-react";
import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Separator } from "@/components/ui/separator";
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
import type { Decision } from "@/components/DecisionQueue";
import { api } from "@/lib/api";

export type ClaimSummary = {
  id: string;
  status: "active" | "released" | "invalidated";
  member_id: string;
  work_session_id: string;
  branch: string;
  worktree: string;
  claimed_at: string;
  acknowledged_context_revision: number | null;
  activity: {
    id: string;
    member_id: string;
    label: string;
    summary: string;
    last_reported_at: string;
    freshness: "recent" | "unknown";
  };
  task: {
    id: string;
    key: string;
    title: string;
    owner_member_id: string;
    linear_identifier: string;
  };
  context: ContextPackage;
};

export type ReviewHandoffSummary = {
  id: string;
  claim_id: string;
  member_id: string;
  task: ClaimSummary["task"];
  pull_number: number;
  pull_request_url: string;
  base_branch: string;
  head_branch: string;
  head_sha: string;
  status: "awaiting_review" | "merged";
  verification_evidence: string[];
  required_checks: string[];
  required_checks_known: boolean;
  checks: { name: string; status: string; conclusion: string | null }[];
  peer_review: {
    login: string;
    state: string;
    url: string;
  } | null;
  policy_status: "pending" | "compliant" | "violation";
  policy_violations: string[];
  merge_commit_sha: string | null;
  linear_sync_state:
    "not_started" | "pending" | "synced" | "failed" | "uncertain";
  last_error: string | null;
  submitted_at: string;
  refreshed_at: string | null;
  merged_at: string | null;
};

type ContextPackage = {
  id: string;
  revision: number;
  approved_spec: { title: string; task_description: string };
  acceptance_criteria: string[];
  context: string;
  contracts: string[];
  dependencies: string[];
  upstream_evidence: string[];
  blockers: string[];
  valid: boolean;
  repository_instructions: string[];
};

type TaskReport = {
  id: string;
  kind: "progress" | "blocker";
  blocker_kind: "implementation" | "scope" | "contract" | null;
  summary: string;
  changed_files: string[];
  contracts: string[];
  evidence: string[];
  created_at: string;
  author: { id: string; name: string };
  freshness: "recent" | "unknown";
  overlaps: {
    task_id: string;
    key: string;
    title: string;
    reasons: string[];
  }[];
};

type TaskDetail = {
  task: {
    id: string;
    key: string;
    title: string;
    description: string;
    acceptance_criteria: string[];
    linear_identifier: string | null;
    linear_url: string | null;
  };
  owner: { id: string; name: string; email: string; role: string };
  context: ContextPackage;
  claim: ClaimSummary | null;
  reports: TaskReport[];
  decisions: Decision[];
  reassignment: Reassignment | null;
  handoff: ReviewHandoffSummary | null;
};

type Member = { id: string; name: string };
type Reassignment = {
  id: string;
  task_id: string;
  request_key: string;
  previous_owner: Member;
  new_owner: Member;
  unfinished_work: string;
  state: "pending" | "synced" | "failed" | "uncertain";
  attempts: number;
  last_error: string | null;
  created_at: string;
  completed_at: string | null;
};

function DetailList({ title, items }: { title: string; items: string[] }) {
  return (
    <section className="context-section">
      <h3>{title}</h3>
      {items.length ? (
        <ul>
          {items.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      ) : (
        <p className="muted">None</p>
      )}
    </section>
  );
}

export function TaskDetails({
  taskId,
  members,
  coordinator,
  onChanged,
  onClose,
}: {
  taskId: string | null;
  members: Member[];
  coordinator: boolean;
  onChanged: () => Promise<void>;
  onClose: () => void;
}) {
  const [detail, setDetail] = useState<TaskDetail | null>(null);
  const [error, setError] = useState("");
  const [reassigning, setReassigning] = useState(false);
  const [newOwnerId, setNewOwnerId] = useState("");
  const [unfinishedWork, setUnfinishedWork] = useState("");
  const [requestKey, setRequestKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  useEffect(() => {
    if (!taskId) {
      setDetail(null);
      setError("");
      setReassigning(false);
      return;
    }
    api<TaskDetail>(`/tasks/${taskId}`)
      .then(setDetail)
      .catch((reason: Error) => setError(reason.message));
  }, [taskId]);

  async function reload() {
    if (taskId) setDetail(await api<TaskDetail>(`/tasks/${taskId}`));
  }

  async function submitReassignment() {
    if (!taskId || !newOwnerId || !unfinishedWork.trim()) return;
    setBusy(true);
    setError("");
    try {
      await api(`/tasks/${taskId}/reassign`, "POST", {
        request_key: requestKey,
        new_owner_member_id: newOwnerId,
        unfinished_work: unfinishedWork,
      });
      setReassigning(false);
      await reload();
      await onChanged();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function retryReassignment() {
    if (!detail?.reassignment) return;
    setBusy(true);
    setError("");
    try {
      await api(`/reassignments/${detail.reassignment.id}/retry`, "POST");
      await reload();
      await onChanged();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function refreshHandoff() {
    if (!detail?.handoff || !taskId) return;
    setRefreshing(true);
    setError("");
    try {
      await api(`/review-handoffs/${detail.handoff.id}/refresh`, "POST");
      setDetail(await api<TaskDetail>(`/tasks/${taskId}`));
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setRefreshing(false);
    }
  }

  return (
    <Dialog open={Boolean(taskId)} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="task-dialog">
        {!detail && !error ? (
          <div className="status" role="status">
            <Loader2 className="spin" /> Loading task context…
          </div>
        ) : error ? (
          <p className="error" role="alert">
            {error}
          </p>
        ) : detail ? (
          <>
            <DialogHeader>
              <div className="task-dialog-title">
                <Badge variant="outline">{detail.task.key}</Badge>
                <DialogTitle>{detail.task.title}</DialogTitle>
              </div>
              <DialogDescription>
                Owned by {detail.owner.name} · Context revision{" "}
                {detail.context.revision}
              </DialogDescription>
            </DialogHeader>
            <div className="task-detail-meta">
              {detail.claim ? (
                <>
                  <Badge
                    variant="outline"
                    className="status-pill status-recent"
                  >
                    Claimed
                  </Badge>
                  <span>
                    <GitBranch size={14} /> {detail.claim.branch}
                  </span>
                  <span>
                    <FolderGit2 size={14} /> {detail.claim.worktree}
                  </span>
                  <Badge
                    variant="outline"
                    className={`status-pill ${
                      detail.claim.acknowledged_context_revision
                        ? "status-joined"
                        : "status-unknown"
                    }`}
                  >
                    {detail.claim.acknowledged_context_revision
                      ? `Acknowledged r${detail.claim.acknowledged_context_revision}`
                      : "Awaiting acknowledgment"}
                  </Badge>
                </>
              ) : (
                <Badge variant="outline" className="status-pill status-idle">
                  Unclaimed
                </Badge>
              )}
              {!detail.context.valid && (
                <Badge variant="outline" className="status-pill status-unknown">
                  Reassessment required
                </Badge>
              )}
              {detail.task.linear_url && (
                <a
                  href={detail.task.linear_url}
                  target="_blank"
                  rel="noreferrer"
                >
                  {detail.task.linear_identifier}
                  <ExternalLink size={13} />
                </a>
              )}
              {coordinator &&
                members.some((member) => member.id !== detail.owner.id) && (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => {
                      const nextOwner = members.find(
                        (member) => member.id !== detail.owner.id,
                      );
                      setNewOwnerId(nextOwner?.id || "");
                      setUnfinishedWork("");
                      setRequestKey(
                        `reassign-${crypto.randomUUID().slice(0, 8)}`,
                      );
                      setReassigning(true);
                    }}
                  >
                    Reassign
                  </Button>
                )}
            </div>
            <Separator />
            <section className="context-section approved-spec">
              <h3>Approved spec</h3>
              <strong>{detail.context.approved_spec.title}</strong>
              <p>{detail.context.approved_spec.task_description}</p>
            </section>
            <section className="context-section approved-spec">
              <h3>Task context</h3>
              <p>{detail.context.context || "None"}</p>
            </section>
            {detail.claim && (
              <section className="context-section approved-spec">
                <h3>Last reported activity</h3>
                <strong>{detail.claim.activity.summary}</strong>
                <p>
                  {detail.claim.activity.label} ·{" "}
                  {new Date(
                    detail.claim.activity.last_reported_at,
                  ).toLocaleString()}
                </p>
              </section>
            )}
            {detail.reassignment && (
              <section className="reassignment-status">
                <div>
                  <h3>Ownership reassignment</h3>
                  <Badge
                    variant="outline"
                    className={`status-pill ${
                      detail.reassignment.state === "synced"
                        ? "status-joined"
                        : "status-unknown"
                    }`}
                  >
                    {detail.reassignment.state}
                  </Badge>
                </div>
                <strong>
                  {detail.reassignment.previous_owner.name} →{" "}
                  {detail.reassignment.new_owner.name}
                </strong>
                <p>{detail.reassignment.unfinished_work}</p>
                {detail.reassignment.last_error && (
                  <p className="error">{detail.reassignment.last_error}</p>
                )}
                {coordinator && detail.reassignment.state !== "synced" && (
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={busy}
                    onClick={retryReassignment}
                  >
                    {busy && <Loader2 className="spin" />} Retry synchronization
                  </Button>
                )}
              </section>
            )}
            {reassigning && (
              <section className="reassignment-form">
                <h3>Reassign unfinished work</h3>
                <label>
                  New owner
                  <Select value={newOwnerId} onValueChange={setNewOwnerId}>
                    <SelectTrigger aria-label="New owner">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {members
                        .filter((member) => member.id !== detail.owner.id)
                        .map((member) => (
                          <SelectItem key={member.id} value={member.id}>
                            {member.name}
                          </SelectItem>
                        ))}
                    </SelectContent>
                  </Select>
                </label>
                <label>
                  Unfinished work handling
                  <Textarea
                    value={unfinishedWork}
                    onChange={(event) => setUnfinishedWork(event.target.value)}
                    minLength={1}
                    maxLength={1000}
                    autoFocus
                  />
                </label>
                <div>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => setReassigning(false)}
                  >
                    Cancel
                  </Button>
                  <Button
                    size="sm"
                    disabled={busy || !newOwnerId || !unfinishedWork.trim()}
                    onClick={submitReassignment}
                  >
                    {busy && <Loader2 className="spin" />} Confirm reassignment
                  </Button>
                </div>
              </section>
            )}
            {detail.handoff && (
              <section
                className="review-handoff"
                aria-labelledby="review-heading"
              >
                <div className="review-heading">
                  <div>
                    <h3 id="review-heading">Review handoff</h3>
                    <a
                      href={detail.handoff.pull_request_url}
                      target="_blank"
                      rel="noreferrer"
                    >
                      <GitPullRequest size={14} /> PR #
                      {detail.handoff.pull_number}
                      <ExternalLink size={12} />
                    </a>
                  </div>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label="Refresh review evidence"
                    disabled={refreshing}
                    onClick={refreshHandoff}
                  >
                    <RefreshCw size={14} className={refreshing ? "spin" : ""} />
                  </Button>
                </div>
                <div className="review-badges">
                  <Badge
                    variant="outline"
                    className="status-pill status-recent"
                  >
                    {detail.handoff.status === "merged"
                      ? "Merged"
                      : "Awaiting review"}
                  </Badge>
                  <Badge
                    variant="outline"
                    className={`status-pill ${
                      detail.handoff.policy_status === "compliant"
                        ? "status-joined"
                        : detail.handoff.policy_status === "violation"
                          ? "status-unknown"
                          : "status-idle"
                    }`}
                  >
                    Policy {detail.handoff.policy_status}
                  </Badge>
                  <Badge
                    variant="outline"
                    className={`status-pill ${
                      detail.handoff.linear_sync_state === "synced"
                        ? "status-joined"
                        : "status-idle"
                    }`}
                  >
                    Linear {detail.handoff.linear_sync_state.replace("_", " ")}
                  </Badge>
                </div>
                <p className="review-branch">
                  <GitBranch size={14} /> {detail.handoff.head_branch} →{" "}
                  {detail.handoff.base_branch}
                </p>
                <div className="review-columns">
                  <div>
                    <h4>Checks</h4>
                    {detail.handoff.checks.length ? (
                      detail.handoff.checks.map((check) => (
                        <div key={check.name} className="review-check">
                          <span>{check.name}</span>
                          <Badge
                            variant="outline"
                            className={`status-pill ${
                              check.conclusion === "success"
                                ? "status-joined"
                                : "status-unknown"
                            }`}
                          >
                            {check.conclusion || check.status}
                          </Badge>
                        </div>
                      ))
                    ) : (
                      <p className="muted">No check results yet.</p>
                    )}
                  </div>
                  <div>
                    <h4>Peer review</h4>
                    {detail.handoff.peer_review ? (
                      <p>Approved by @{detail.handoff.peer_review.login}</p>
                    ) : (
                      <p className="muted">Awaiting another team member.</p>
                    )}
                  </div>
                  <div>
                    <h4>Verification</h4>
                    <ul>
                      {detail.handoff.verification_evidence.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  </div>
                </div>
                {detail.handoff.policy_violations.length > 0 && (
                  <div className="review-warning" role="status">
                    <strong>Merge policy warning</strong>
                    <ul>
                      {detail.handoff.policy_violations.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {detail.handoff.last_error && (
                  <p className="error">{detail.handoff.last_error}</p>
                )}
              </section>
            )}
            <div className="context-grid">
              <DetailList
                title="Acceptance criteria"
                items={detail.context.acceptance_criteria}
              />
              <DetailList title="Contracts" items={detail.context.contracts} />
              <DetailList
                title="Dependencies"
                items={detail.context.dependencies}
              />
              <DetailList
                title="Upstream evidence"
                items={detail.context.upstream_evidence}
              />
              <DetailList title="Blockers" items={detail.context.blockers} />
              <DetailList
                title="Repository instructions"
                items={detail.context.repository_instructions}
              />
            </div>
            <Separator />
            <section className="context-section task-reports">
              <h3>Task reports</h3>
              <div className="data-table">
                <Table aria-label="Task reports">
                  <TableHeader>
                    <TableRow>
                      <TableHead>Update</TableHead>
                      <TableHead>Author</TableHead>
                      <TableHead>State</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {detail.reports.map((report) => (
                      <TableRow key={report.id}>
                        <TableCell className="report-summary">
                          <strong>{report.summary}</strong>
                          {report.overlaps.map((overlap) => (
                            <span
                              key={overlap.task_id}
                              className="overlap-note"
                            >
                              Possible overlap with {overlap.key}:{" "}
                              {overlap.reasons.join(", ")}
                            </span>
                          ))}
                        </TableCell>
                        <TableCell>
                          <strong>{report.author.name}</strong>
                          <time dateTime={report.created_at}>
                            {new Date(report.created_at).toLocaleString()}
                          </time>
                        </TableCell>
                        <TableCell>
                          <Badge
                            variant="outline"
                            className={`status-pill ${
                              report.kind === "blocker"
                                ? "status-unknown"
                                : "status-recent"
                            }`}
                          >
                            {report.blocker_kind
                              ? report.blocker_kind[0].toUpperCase() +
                                report.blocker_kind.slice(1)
                              : "Progress"}
                          </Badge>
                        </TableCell>
                      </TableRow>
                    ))}
                    {detail.reports.length === 0 && (
                      <TableRow>
                        <TableCell colSpan={3} className="empty-table-cell">
                          No task reports yet.
                        </TableCell>
                      </TableRow>
                    )}
                  </TableBody>
                </Table>
              </div>
            </section>
            {detail.decisions.length > 0 && (
              <section className="context-section task-decisions">
                <h3>Coordination decisions</h3>
                {detail.decisions.map((decision) => (
                  <div key={decision.id} className="task-decision">
                    <Badge
                      variant="outline"
                      className={`status-pill ${
                        decision.status === "open"
                          ? "status-unknown"
                          : "status-joined"
                      }`}
                    >
                      {decision.status}
                    </Badge>
                    <strong>{decision.summary}</strong>
                    {decision.resolution && <p>{decision.resolution}</p>}
                  </div>
                ))}
              </section>
            )}
          </>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}
