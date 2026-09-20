import {
  ExternalLink,
  GitBranch,
  GitPullRequest,
  Loader2,
  RefreshCw,
} from "lucide-react";
import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { BranchPicker } from "@/components/BranchPicker";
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
import type { Member, TaskDetail } from "@/lib/contracts";
import { api } from "@/lib/api";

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
  currentMemberId,
  onChanged,
  onClose,
}: {
  taskId: string | null;
  members: Member[];
  coordinator: boolean;
  currentMemberId: string;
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
  const [checkingLinear, setCheckingLinear] = useState(false);
  const [revisionWork, setRevisionWork] = useState("");
  const [branchPickerOpen, setBranchPickerOpen] = useState(false);
  const [repositoryBranches, setRepositoryBranches] = useState<
    {
      name: string;
      sha: string;
      protected: boolean;
      default: boolean;
    }[]
  >([]);
  const [earlyStartContracts, setEarlyStartContracts] = useState<
    Record<string, string>
  >({});

  useEffect(() => {
    if (!taskId) {
      setDetail(null);
      setError("");
      setReassigning(false);
      setEarlyStartContracts({});
      setRevisionWork("");
      return;
    }
    api<TaskDetail>(`/tasks/${taskId}`)
      .then(setDetail)
      .catch((reason: Error) => setError(reason.message));
    api<{
      branches: {
        name: string;
        sha: string;
        protected: boolean;
        default: boolean;
      }[];
    }>("/github/branches")
      .then((result) => setRepositoryBranches(result.branches))
      .catch(() => setRepositoryBranches([]));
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

  async function requestBranchMove(branch: string) {
    const lease = detail?.claim?.branch_lease;
    if (!lease) return;
    setBusy(true);
    setError("");
    try {
      await api(`/branch-leases/${lease.id}/move-request`, "POST", {
        request_key: `move-${crypto.randomUUID().slice(0, 12)}`,
        branch,
      });
      setBranchPickerOpen(false);
      await reload();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function decideBranchMove(approved: boolean) {
    const lease = detail?.claim?.branch_lease;
    if (!lease?.move_request_key) return;
    setBusy(true);
    setError("");
    try {
      await api(`/branch-leases/${lease.id}/move-decision`, "POST", {
        request_key: lease.move_request_key,
        approved,
      });
      await reload();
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

  async function authorizeEarlyStart(
    dependency: TaskDetail["dependencies"][number],
  ) {
    if (!taskId) return;
    const contract =
      earlyStartContracts[dependency.task_id] || dependency.shared_contracts[0];
    if (!contract) return;
    setBusy(true);
    setError("");
    try {
      setDetail(
        await api<TaskDetail>(
          `/tasks/${taskId}/dependencies/${dependency.task_id}/early-start`,
          "POST",
          { contract },
        ),
      );
      await onChanged();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function checkLinear() {
    if (!taskId) return;
    setCheckingLinear(true);
    setError("");
    try {
      setDetail(
        await api<TaskDetail>(`/tasks/${taskId}/linear-refresh`, "POST", {}),
      );
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setCheckingLinear(false);
    }
  }

  async function approveRevision() {
    if (!detail?.reassessment || !taskId) return;
    const ownerChanged =
      detail.reassessment.previous_owner.id !==
      detail.reassessment.proposed_owner.id;
    setBusy(true);
    setError("");
    try {
      setDetail(
        await api<TaskDetail>(
          `/reassessments/${detail.reassessment.id}/approve`,
          "POST",
          ownerChanged ? { unfinished_work: revisionWork } : {},
        ),
      );
      await onChanged();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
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
                    <GitBranch size={14} />{" "}
                    {detail.claim.branch_lease?.branch || detail.claim.branch}
                  </span>
                  <Badge variant="outline" className="status-pill status-idle">
                    {detail.claim.branch_lease
                      ? detail.claim.branch_lease.status.replaceAll("_", " ")
                      : "Branch confirmation required"}
                  </Badge>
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
              <Badge
                variant="outline"
                className={`status-pill ${
                  detail.eligibility.eligible
                    ? "status-joined"
                    : "status-unknown"
                }`}
              >
                {detail.eligibility.eligible ? "Eligible" : "Waiting"}
              </Badge>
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
              {coordinator && detail.task.linear_identifier && (
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={checkingLinear}
                  onClick={checkLinear}
                >
                  <RefreshCw
                    size={14}
                    className={checkingLinear ? "spin" : ""}
                  />
                  Check Linear
                </Button>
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
              {detail.claim?.branch_lease?.owner.id === currentMemberId &&
                detail.claim.branch_lease.status === "active" &&
                !detail.claim.branch_lease.pending_branch && (
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={busy}
                    onClick={() => setBranchPickerOpen(true)}
                  >
                    <GitBranch size={14} /> Move branch
                  </Button>
                )}
              {coordinator &&
                detail.claim?.branch_lease?.pending_branch &&
                !detail.claim.branch_lease.move_approved_by_id && (
                  <>
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={busy}
                      onClick={() => decideBranchMove(false)}
                    >
                      Decline branch move
                    </Button>
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={busy}
                      onClick={() => decideBranchMove(true)}
                    >
                      Approve {detail.claim.branch_lease.pending_branch}
                    </Button>
                  </>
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
            {detail.reassessment && (
              <section className="reassessment-review">
                <div className="reassessment-heading">
                  <div>
                    <h3>Context reassessment</h3>
                    <p>{detail.reassessment.summary}</p>
                  </div>
                  <Badge
                    variant="outline"
                    className={`status-pill ${
                      detail.reassessment.status === "approved"
                        ? "status-joined"
                        : "status-unknown"
                    }`}
                  >
                    {detail.reassessment.status}
                  </Badge>
                </div>
                <div className="reassessment-affected">
                  <span>Affected work</span>
                  {detail.reassessment.affected_tasks.map((task) => (
                    <Badge key={task.id} variant="outline">
                      {task.key}
                    </Badge>
                  ))}
                </div>
                <div className="data-table reassessment-diff">
                  <Table aria-label="Context changes">
                    <TableHeader>
                      <TableRow>
                        <TableHead>Field</TableHead>
                        <TableHead>Before</TableHead>
                        <TableHead>After</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {detail.context_diff.map((change) => (
                        <TableRow key={change.field}>
                          <TableCell>
                            <strong>{change.field}</strong>
                          </TableCell>
                          <TableCell>{change.before}</TableCell>
                          <TableCell>{change.after}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
                {detail.reassessment.status === "pending" ? (
                  <>
                    <p className="reassessment-note">
                      Coordination actions are waiting for approval. Local
                      editing cannot be forcibly paused.
                    </p>
                    {coordinator &&
                      detail.reassessment.previous_owner.id !==
                        detail.reassessment.proposed_owner.id && (
                        <label>
                          Unfinished work handling
                          <Textarea
                            value={revisionWork}
                            onChange={(event) =>
                              setRevisionWork(event.target.value)
                            }
                            minLength={1}
                            maxLength={1000}
                          />
                        </label>
                      )}
                    {coordinator && (
                      <Button
                        size="sm"
                        disabled={
                          busy ||
                          (detail.reassessment.previous_owner.id !==
                            detail.reassessment.proposed_owner.id &&
                            !revisionWork.trim())
                        }
                        onClick={approveRevision}
                      >
                        {busy && <Loader2 className="spin" />}
                        Approve revision
                      </Button>
                    )}
                  </>
                ) : (
                  <p className="reassessment-note">
                    {detail.claim?.acknowledged_context_revision ===
                    detail.context.revision
                      ? `Context revision ${detail.context.revision} acknowledged.`
                      : `Agents must acknowledge context revision ${detail.context.revision} before reporting or handoff.`}
                  </p>
                )}
              </section>
            )}
            {detail.dependencies.length > 0 && (
              <section className="context-section task-dependencies">
                <h3>Dependencies</h3>
                <p className="dependency-summary">
                  {detail.eligibility.reason}
                </p>
                <div className="data-table">
                  <Table aria-label="Task dependencies">
                    <TableHeader>
                      <TableRow>
                        <TableHead>Prerequisite</TableHead>
                        <TableHead>Status</TableHead>
                        <TableHead>Reason</TableHead>
                        {coordinator && <TableHead>Early start</TableHead>}
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {detail.dependencies.map((dependency) => (
                        <TableRow key={dependency.task_id}>
                          <TableCell>
                            <strong>{dependency.key}</strong>
                            <span>{dependency.title}</span>
                          </TableCell>
                          <TableCell>
                            <Badge
                              variant="outline"
                              className={`status-pill ${
                                dependency.status === "merged"
                                  ? "status-joined"
                                  : dependency.status === "early_start"
                                    ? "status-early"
                                    : "status-unknown"
                              }`}
                            >
                              {dependency.status === "early_start"
                                ? "Early start"
                                : dependency.status[0].toUpperCase() +
                                  dependency.status.slice(1)}
                            </Badge>
                          </TableCell>
                          <TableCell>{dependency.reason}</TableCell>
                          {coordinator && (
                            <TableCell>
                              {dependency.status === "waiting" &&
                              dependency.shared_contracts.length > 0 ? (
                                <div className="early-start-action">
                                  <Select
                                    value={
                                      earlyStartContracts[dependency.task_id] ||
                                      dependency.shared_contracts[0]
                                    }
                                    onValueChange={(contract) =>
                                      setEarlyStartContracts((current) => ({
                                        ...current,
                                        [dependency.task_id]: contract,
                                      }))
                                    }
                                  >
                                    <SelectTrigger
                                      aria-label={`Contract for ${dependency.key}`}
                                    >
                                      <SelectValue />
                                    </SelectTrigger>
                                    <SelectContent>
                                      {dependency.shared_contracts.map(
                                        (contract) => (
                                          <SelectItem
                                            key={contract}
                                            value={contract}
                                          >
                                            {contract}
                                          </SelectItem>
                                        ),
                                      )}
                                    </SelectContent>
                                  </Select>
                                  <Button
                                    size="sm"
                                    variant="secondary"
                                    disabled={busy}
                                    onClick={() =>
                                      authorizeEarlyStart(dependency)
                                    }
                                  >
                                    Authorize
                                  </Button>
                                </div>
                              ) : dependency.evidence_url ? (
                                <a
                                  href={dependency.evidence_url}
                                  target="_blank"
                                  rel="noreferrer"
                                >
                                  Merge evidence <ExternalLink size={12} />
                                </a>
                              ) : (
                                <span className="muted">
                                  {dependency.status === "waiting"
                                    ? "No shared contract"
                                    : dependency.contract || "Authorized"}
                                </span>
                              )}
                            </TableCell>
                          )}
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              </section>
            )}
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
            {detail.claim?.branch_lease && (
              <BranchPicker
                open={branchPickerOpen}
                onOpenChange={setBranchPickerOpen}
                branches={repositoryBranches.map((branch) => ({
                  name: branch.name,
                  current: branch.name === detail.claim?.branch_lease?.branch,
                  isDefault: branch.default,
                  isRemote: true,
                  remoteName: "origin",
                  checkedOut: false,
                  protected: branch.protected,
                  sha: branch.sha,
                }))}
                leases={[detail.claim.branch_lease]}
                currentLease={detail.claim.branch_lease}
                currentMemberId={currentMemberId}
                suggestedBranch={`${detail.claim.branch_lease.branch}-next`}
                busy={busy}
                onChoose={(branch) => requestBranchMove(branch)}
              />
            )}
          </>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}
