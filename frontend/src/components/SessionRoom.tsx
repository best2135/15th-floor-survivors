import {
  AlertTriangle,
  Bot,
  Check,
  ChevronRight,
  GitBranch,
  Lightbulb,
  Loader2,
  MessageSquareText,
  Send,
  TerminalSquare,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";

import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { BranchPicker } from "@/components/BranchPicker";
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
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";
import type {
  CollaborationSession,
  BranchLease,
  LocalEnvironment,
  PermissionRequest,
  PromptRequest,
  SessionEvent,
  SessionIdea,
  Workspace,
} from "@/lib/contracts";

type GitHubBranches = {
  branches: {
    name: string;
    sha: string;
    protected: boolean;
    default: boolean;
  }[];
  fetched_at: string;
};

function initials(name: string) {
  return name
    .split(" ")
    .map((part) => part[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();
}

function promptStatusClass(status: PromptRequest["status"]) {
  if (status === "approved" || status === "completed") return "status-joined";
  if (status === "declined" || status === "failed") return "status-unknown";
  return "status-idle";
}

export function SessionRoom({
  sessionId,
  workspace,
  coordinator,
  onOpenDelivery,
  onOpenAgent,
  onStartFromIdea,
}: {
  sessionId: string;
  workspace: Workspace;
  coordinator: boolean;
  onOpenDelivery: () => void;
  onOpenAgent: () => void;
  onStartFromIdea: (idea: SessionIdea) => void;
}) {
  const [detail, setDetail] = useState<CollaborationSession | null>(null);
  const [environments, setEnvironments] = useState<LocalEnvironment[]>([]);
  const [pairingCode, setPairingCode] = useState("");
  const [message, setMessage] = useState("");
  const [target, setTarget] = useState("team");
  const [permissionMode, setPermissionMode] = useState<
    "read_only" | "workspace_write"
  >("workspace_write");
  const [ideaTitle, setIdeaTitle] = useState("");
  const [ideaBody, setIdeaBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [promotionOpen, setPromotionOpen] = useState(false);
  const [promotionEvents, setPromotionEvents] = useState<string[]>([]);
  const [promotionIdeas, setPromotionIdeas] = useState<string[]>([]);
  const [branchPrompt, setBranchPrompt] = useState<PromptRequest | null>(null);
  const [branchPickerOpen, setBranchPickerOpen] = useState(false);
  const [repositoryBranches, setRepositoryBranches] = useState<
    GitHubBranches["branches"]
  >([]);

  const load = useCallback(async () => {
    const [session, nextEnvironments] = await Promise.all([
      api<CollaborationSession>(`/collaboration-sessions/${sessionId}`),
      api<LocalEnvironment[]>("/environments"),
    ]);
    setDetail(session);
    setEnvironments(nextEnvironments);
  }, [sessionId]);

  useEffect(() => {
    setDetail(null);
    setError("");
    setTarget("team");
    setMessage("");
    load().catch((reason: Error) => setError(reason.message));
    const timer = window.setInterval(() => {
      load().catch(() => undefined);
    }, 5000);
    return () => window.clearInterval(timer);
  }, [load]);

  useEffect(() => {
    api<GitHubBranches>("/github/branches")
      .then((result) => setRepositoryBranches(result.branches))
      .catch(() => setRepositoryBranches([]));
  }, [sessionId]);

  const promptById = useMemo(
    () =>
      new Map(
        (detail?.prompt_requests || []).map((prompt) => [prompt.id, prompt]),
      ),
    [detail],
  );
  const permissionById = useMemo(
    () =>
      new Map(
        (detail?.permission_requests || []).map((request) => [
          request.id,
          request,
        ]),
      ),
    [detail],
  );
  const targetEnvironment = environments.find(
    (environment) => environment.member.id === target,
  );
  const targetExhausted = targetEnvironment?.usage_state === "exhausted";

  async function sendMessage() {
    if (!detail || !message.trim() || targetExhausted) return;
    setBusy(true);
    setError("");
    try {
      const key = crypto.randomUUID().slice(0, 12);
      if (target === "team") {
        await api(`/collaboration-sessions/${sessionId}/messages`, "POST", {
          event_key: `message-${key}`,
          body: message,
        });
      } else {
        await api(
          `/collaboration-sessions/${sessionId}/prompt-requests`,
          "POST",
          {
            request_key: `prompt-${key}`,
            target_member_id: target,
            prompt: message,
            permission_mode: permissionMode,
          },
        );
      }
      setMessage("");
      await load();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function decidePrompt(
    promptId: string,
    decision: "approve" | "decline",
  ) {
    setBusy(true);
    setError("");
    try {
      const next = await api<PromptRequest>(
        `/prompt-requests/${promptId}/${decision}`,
        "POST",
        {},
      );
      if (
        decision === "approve" &&
        next.permission_mode === "workspace_write" &&
        !next.branch_lease
      ) {
        setBranchPrompt(next);
        setBranchPickerOpen(true);
      }
      await load();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function reserveBranch(branch: string) {
    if (!branchPrompt) return;
    setBusy(true);
    setError("");
    try {
      await api(`/prompt-requests/${branchPrompt.id}/branch-lease`, "POST", {
        reservation_key: `reserve-${branchPrompt.request_key}`,
        branch,
      });
      setBranchPickerOpen(false);
      setBranchPrompt(null);
      await load();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function retryPrompt(promptId: string) {
    setBusy(true);
    setError("");
    try {
      await api(`/prompt-requests/${promptId}/retry`, "POST", {});
      await load();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function cancelPrompt(promptId: string) {
    const prompt = detail?.prompt_requests.find((item) => item.id === promptId);
    const t3Attempt = prompt?.attempts.at(-1)?.backend === "t3";
    setBusy(true);
    setError("");
    try {
      await api(`/prompt-requests/${promptId}/cancel`, "POST", {});
      if (t3Attempt) onOpenAgent();
      else await load();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function promoteSession() {
    setBusy(true);
    setError("");
    try {
      setDetail(
        await api<CollaborationSession>(
          `/collaboration-sessions/${sessionId}/promote`,
          "POST",
          { event_ids: promotionEvents, idea_ids: promotionIdeas },
        ),
      );
      setPromotionOpen(false);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function openPromotion() {
    if (!detail) return;
    setPromotionEvents(
      detail.events
        .filter((event) =>
          ["message", "prompt_request", "agent_message"].includes(event.kind),
        )
        .map((event) => event.id),
    );
    setPromotionIdeas(
      detail.ideas
        .filter((idea) => idea.status === "accepted")
        .map((idea) => idea.id),
    );
    setPromotionOpen(true);
  }

  async function decidePermission(
    requestId: string,
    decision: "approved" | "declined",
  ) {
    setBusy(true);
    setError("");
    try {
      await api(`/permission-requests/${requestId}/decision`, "POST", {
        decision,
      });
      await load();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function addIdea() {
    if (!ideaTitle.trim() || !ideaBody.trim()) return;
    setBusy(true);
    setError("");
    try {
      await api(`/collaboration-sessions/${sessionId}/ideas`, "POST", {
        idea_key: `idea-${crypto.randomUUID().slice(0, 12)}`,
        title: ideaTitle,
        body: ideaBody,
      });
      setIdeaTitle("");
      setIdeaBody("");
      await load();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function setIdeaStatus(
    ideaId: string,
    status: "accepted" | "rejected",
  ) {
    setBusy(true);
    try {
      await api(`/ideas/${ideaId}/status`, "POST", { status });
      await load();
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function createPairingCode() {
    setBusy(true);
    setError("");
    try {
      const pairing = await api<{ code: string }>(
        "/environments/pairing-codes",
        "POST",
        {},
      );
      setPairingCode(pairing.code);
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!detail) {
    return (
      <div className="session-loading" role="status">
        {error ? (
          <span className="error">{error}</span>
        ) : (
          <Loader2 className="spin" />
        )}
      </div>
    );
  }

  const participant = detail.session.participant_ids.includes(
    workspace.current_member.id,
  );
  const sessionLeases = detail.prompt_requests
    .map((prompt) => prompt.branch_lease)
    .filter((lease): lease is BranchLease => Boolean(lease))
    .filter(
      (lease, index, leases) =>
        leases.findIndex((item) => item.id === lease.id) === index,
    );
  const sessionLease = sessionLeases[0] || null;

  return (
    <div className="session-workspace">
      <section className="session-center">
        <header className="session-header">
          <div>
            <div className="session-kicker">
              <Badge variant="outline">
                {detail.session.workflow === "prompt"
                  ? "Prompt session"
                  : "Structured delivery"}
              </Badge>
              <span>best2135/15th-floor-survivors</span>
              {sessionLease && (
                <Badge variant="outline" className="branch-header-badge">
                  <GitBranch size={12} /> {sessionLease.branch} ·{" "}
                  {sessionLease.status.replaceAll("_", " ")}
                </Badge>
              )}
            </div>
            <h1>{detail.session.title}</h1>
            {detail.source_idea && (
              <div className="session-source-idea">
                <Lightbulb size={14} />
                <span>From accepted idea</span>
                <strong>{detail.source_idea.title}</strong>
                <small>Revision {detail.session.source_idea_revision}</small>
              </div>
            )}
          </div>
          <div className="session-header-actions">
            <Button variant="ghost" size="sm" onClick={onOpenAgent}>
              <TerminalSquare size={14} /> Open agent workspace
            </Button>
            {detail.session.workflow === "prompt" && coordinator ? (
              <Button
                variant="secondary"
                size="sm"
                disabled={busy}
                onClick={openPromotion}
              >
                Promote to structured <ChevronRight size={14} />
              </Button>
            ) : detail.session.workflow === "structured" ? (
              <Button variant="secondary" size="sm" onClick={onOpenDelivery}>
                Open delivery workspace <ChevronRight size={14} />
              </Button>
            ) : null}
          </div>
        </header>
        {detail.warnings.length > 0 && detail.session.workflow === "prompt" && (
          <div className="promotion-warning" role="status">
            <AlertTriangle size={15} />
            <div>
              <strong>Structured delivery may fit this work</strong>
              <span>{detail.warnings.join(" ")}</span>
            </div>
          </div>
        )}
        <div className="session-timeline" aria-live="polite">
          {detail.events.map((event) => (
            <TimelineEvent
              key={event.id}
              event={event}
              prompt={
                typeof event.data.prompt_request_id === "string"
                  ? promptById.get(event.data.prompt_request_id)
                  : undefined
              }
              permission={
                typeof event.data.permission_request_id === "string"
                  ? permissionById.get(event.data.permission_request_id)
                  : undefined
              }
              currentMemberId={workspace.current_member.id}
              busy={busy}
              onDecision={decidePrompt}
              onRetry={retryPrompt}
              onCancel={cancelPrompt}
              onOpenAgent={onOpenAgent}
              onPermission={decidePermission}
              onChooseBranch={(prompt) => {
                setBranchPrompt(prompt);
                setBranchPickerOpen(true);
              }}
            />
          ))}
        </div>
        {error && (
          <p className="session-error error" role="alert">
            {error}
          </p>
        )}
        <div className="session-composer">
          <Textarea
            aria-label="Message or prompt"
            value={message}
            onChange={(event) => setMessage(event.target.value)}
            placeholder={
              participant
                ? "Message the team or request an agent…"
                : "You can read this session"
            }
            disabled={!participant || busy}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                void sendMessage();
              }
            }}
          />
          {targetExhausted && (
            <p className="usage-blocked" role="status">
              {targetEnvironment.member.name}&apos;s Codex usage is exhausted.
              New requests resume after its next reported reset.
            </p>
          )}
          <div className="composer-controls">
            <Select
              value={target}
              onValueChange={setTarget}
              disabled={!participant || detail.session.workflow !== "prompt"}
            >
              <SelectTrigger aria-label="Message target">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="team">Team message</SelectItem>
                {detail.participants.map((member) => (
                  <SelectItem key={member.id} value={member.id}>
                    {member.name}&apos;s Codex
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            {target !== "team" && (
              <Select
                value={permissionMode}
                onValueChange={(value) =>
                  setPermissionMode(value as typeof permissionMode)
                }
              >
                <SelectTrigger aria-label="Prompt permission">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="workspace_write">
                    Workspace write
                  </SelectItem>
                  <SelectItem value="read_only">Read only</SelectItem>
                </SelectContent>
              </Select>
            )}
            <Button
              size="icon"
              aria-label="Send"
              disabled={
                !participant || busy || !message.trim() || targetExhausted
              }
              onClick={sendMessage}
            >
              {busy ? <Loader2 className="spin" /> : <Send />}
            </Button>
          </div>
        </div>
      </section>
      <aside className="session-rail">
        <section>
          <div className="rail-heading">
            <span>People</span>
            <Badge variant="outline">{detail.participants.length}</Badge>
          </div>
          {!environments.some(
            (environment) =>
              environment.member.id === workspace.current_member.id,
          ) && (
            <div className="pair-environment">
              {pairingCode ? (
                <>
                  <span>Usage pairing code</span>
                  <code>{pairingCode}</code>
                  <small>
                    Expires in 10 minutes. Paste it into the usage reporter.
                  </small>
                </>
              ) : (
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={busy}
                  onClick={createPairingCode}
                >
                  Share Codex usage
                </Button>
              )}
            </div>
          )}
          <div className="participant-list">
            {detail.participants.map((member) => {
              const environment = environments.find(
                (item) => item.member.id === member.id,
              );
              return (
                <div className="participant-row" key={member.id}>
                  <Avatar aria-hidden="true">
                    <AvatarFallback>{initials(member.name)}</AvatarFallback>
                  </Avatar>
                  <div>
                    <strong>
                      {member.name}
                      <i
                        className={`presence-dot ${
                          environment?.connection === "connected"
                            ? "online"
                            : ""
                        }`}
                      />
                    </strong>
                    <span>
                      {environment
                        ? `${environment.label} · ${environment.connection}`
                        : "Agent not paired"}
                    </span>
                    <Usage environment={environment} />
                  </div>
                </div>
              );
            })}
          </div>
        </section>
        <section className="ideas-panel">
          <div className="rail-heading">
            <span>Ideas</span>
            <Lightbulb size={14} />
          </div>
          {participant && (
            <div className="idea-composer">
              <Input
                aria-label="Idea title"
                placeholder="Idea title"
                value={ideaTitle}
                onChange={(event) => setIdeaTitle(event.target.value)}
              />
              <Textarea
                aria-label="Idea details"
                placeholder="Capture it without interrupting the room"
                value={ideaBody}
                onChange={(event) => setIdeaBody(event.target.value)}
              />
              <Button
                variant="secondary"
                size="sm"
                disabled={busy || !ideaTitle.trim() || !ideaBody.trim()}
                onClick={addIdea}
              >
                Add idea
              </Button>
            </div>
          )}
          <div className="idea-list">
            {detail.ideas.map((idea) => (
              <article className="idea-card" key={idea.id}>
                <div>
                  <strong>{idea.title}</strong>
                  <Badge
                    variant="outline"
                    className={`status-pill ${
                      idea.status === "accepted"
                        ? "status-joined"
                        : idea.status === "rejected"
                          ? "status-unknown"
                          : "status-idle"
                    }`}
                  >
                    {idea.status}
                  </Badge>
                </div>
                <p>{idea.body}</p>
                <span>By {idea.author.name}</span>
                {idea.status === "accepted" && (
                  <Button
                    variant="ghost"
                    size="sm"
                    className="idea-start-session"
                    aria-label={`Start session from ${idea.title}`}
                    onClick={() => onStartFromIdea(idea)}
                  >
                    Start session <ChevronRight size={14} />
                  </Button>
                )}
                {coordinator && idea.status === "draft" && (
                  <div className="idea-actions">
                    <Button
                      variant="ghost"
                      size="sm"
                      aria-label={`Reject ${idea.title}`}
                      onClick={() => setIdeaStatus(idea.id, "rejected")}
                    >
                      <X />
                    </Button>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => setIdeaStatus(idea.id, "accepted")}
                    >
                      <Check /> Accept
                    </Button>
                  </div>
                )}
              </article>
            ))}
            {detail.ideas.length === 0 && (
              <p className="rail-empty">
                Ideas stay here until the team uses them.
              </p>
            )}
          </div>
        </section>
      </aside>
      <BranchPicker
        open={branchPickerOpen}
        onOpenChange={setBranchPickerOpen}
        branches={repositoryBranches.map((branch) => ({
          name: branch.name,
          current: false,
          isDefault: branch.default,
          isRemote: true,
          remoteName: "origin",
          checkedOut: false,
          protected: branch.protected,
          sha: branch.sha,
        }))}
        leases={sessionLeases}
        currentLease={branchPrompt?.branch_lease}
        currentMemberId={workspace.current_member.id}
        suggestedBranch={`codex/${branchPrompt?.request_key || "session-work"}`}
        busy={busy}
        onChoose={(branch) => reserveBranch(branch)}
      />
      <Dialog open={promotionOpen} onOpenChange={setPromotionOpen}>
        <DialogContent className="promotion-dialog">
          <DialogHeader>
            <DialogTitle>Promote to Structured delivery</DialogTitle>
            <DialogDescription>
              Select the context Codex should use when proposing the delivery
              plan. Chat and ideas remain internal.
            </DialogDescription>
          </DialogHeader>
          <div className="promotion-selection">
            <section>
              <h3>Messages</h3>
              {detail.events
                .filter((event) =>
                  ["message", "prompt_request", "agent_message"].includes(
                    event.kind,
                  ),
                )
                .map((event) => {
                  const selected = promotionEvents.includes(event.id);
                  return (
                    <Button
                      key={event.id}
                      variant="outline"
                      className={selected ? "selected" : ""}
                      aria-pressed={selected}
                      onClick={() =>
                        setPromotionEvents((current) =>
                          selected
                            ? current.filter((id) => id !== event.id)
                            : [...current, event.id],
                        )
                      }
                    >
                      <span>
                        <strong>{event.author?.name || "Codex"}</strong>
                        <small>{event.body}</small>
                      </span>
                    </Button>
                  );
                })}
            </section>
            <section>
              <h3>Accepted ideas</h3>
              {detail.ideas
                .filter((idea) => idea.status === "accepted")
                .map((idea) => {
                  const selected = promotionIdeas.includes(idea.id);
                  return (
                    <Button
                      key={idea.id}
                      variant="outline"
                      className={selected ? "selected" : ""}
                      aria-pressed={selected}
                      onClick={() =>
                        setPromotionIdeas((current) =>
                          selected
                            ? current.filter((id) => id !== idea.id)
                            : [...current, idea.id],
                        )
                      }
                    >
                      <span>
                        <strong>{idea.title}</strong>
                        <small>{idea.body}</small>
                      </span>
                    </Button>
                  );
                })}
              {detail.ideas.every((idea) => idea.status !== "accepted") && (
                <p className="muted">No accepted ideas in this session.</p>
              )}
            </section>
          </div>
          <div className="dialog-actions">
            <Button variant="ghost" onClick={() => setPromotionOpen(false)}>
              Cancel
            </Button>
            <Button
              disabled={
                busy ||
                (promotionEvents.length === 0 && promotionIdeas.length === 0)
              }
              onClick={promoteSession}
            >
              {busy && <Loader2 className="spin" />}
              Promote session
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function Usage({ environment }: { environment: LocalEnvironment | undefined }) {
  if (!environment) return <small className="usage-label">Usage unknown</small>;
  if (environment.usage_state === "private") {
    return <small className="usage-label">Usage private</small>;
  }
  if (
    environment.session_remaining === null &&
    environment.weekly_remaining === null
  ) {
    return (
      <small className="usage-label">Usage {environment.usage_state}</small>
    );
  }
  return (
    <div className="usage-summary">
      <small className="usage-label">Usage · {environment.usage_state}</small>
      {environment.session_remaining !== null && (
        <div>
          <span title={resetTitle(environment.session_resets_at)}>Session</span>
          <strong>{Math.round(environment.session_remaining)}%</strong>
          <i>
            <b style={{ width: `${environment.session_remaining}%` }} />
          </i>
          <em>{resetTitle(environment.session_resets_at)}</em>
        </div>
      )}
      {environment.weekly_remaining !== null && (
        <div>
          <span title={resetTitle(environment.weekly_resets_at)}>Weekly</span>
          <strong>{Math.round(environment.weekly_remaining)}%</strong>
          <i>
            <b style={{ width: `${environment.weekly_remaining}%` }} />
          </i>
          <em>{resetTitle(environment.weekly_resets_at)}</em>
        </div>
      )}
    </div>
  );
}

function resetTitle(value: string | null) {
  return value
    ? `Resets ${new Date(value).toLocaleString()}`
    : "Reset unavailable";
}

function TimelineEvent({
  event,
  prompt,
  permission,
  currentMemberId,
  busy,
  onDecision,
  onRetry,
  onCancel,
  onOpenAgent,
  onPermission,
  onChooseBranch,
}: {
  event: SessionEvent;
  prompt: PromptRequest | undefined;
  permission: PermissionRequest | undefined;
  currentMemberId: string;
  busy: boolean;
  onDecision: (promptId: string, decision: "approve" | "decline") => void;
  onRetry: (promptId: string) => void;
  onCancel: (promptId: string) => void;
  onOpenAgent: () => void;
  onPermission: (requestId: string, decision: "approved" | "declined") => void;
  onChooseBranch: (prompt: PromptRequest) => void;
}) {
  if (event.kind === "system" || event.kind === "prompt_status") {
    return <div className="timeline-system">{event.body}</div>;
  }
  if (event.kind === "idea") {
    return (
      <div className="timeline-system">
        <Lightbulb size={13} /> {event.body}
      </div>
    );
  }
  if (event.kind === "permission_request" && permission) {
    const canDecide =
      permission.owner.id === currentMemberId &&
      permission.status === "waiting";
    return (
      <article className="prompt-event permission-event">
        <div className="prompt-event-heading">
          <Bot size={15} />
          <strong>Codex permission</strong>
          <Badge
            variant="outline"
            className={`status-pill ${
              permission.status === "approved"
                ? "status-joined"
                : permission.status === "declined"
                  ? "status-unknown"
                  : "status-idle"
            }`}
          >
            {permission.status}
          </Badge>
        </div>
        <p>{permission.summary}</p>
        <span>{permission.kind.replaceAll("_", " ")}</span>
        {canDecide && (
          <div className="prompt-actions">
            <Button
              variant="ghost"
              size="sm"
              disabled={busy}
              onClick={() => onPermission(permission.id, "declined")}
            >
              Decline
            </Button>
            <Button
              size="sm"
              disabled={busy}
              onClick={() => onPermission(permission.id, "approved")}
            >
              Approve permission
            </Button>
          </div>
        )}
      </article>
    );
  }
  if (event.kind === "prompt_request" && prompt) {
    const latestAttempt = prompt.attempts.at(-1);
    const bindingT3Turn =
      prompt.status === "starting" &&
      latestAttempt?.backend === "t3" &&
      !latestAttempt.external_turn_id;
    const canDecide =
      prompt.target.id === currentMemberId &&
      prompt.status === "waiting_for_owner";
    return (
      <article className="prompt-event">
        <div className="prompt-event-heading">
          <Bot size={15} />
          <strong>{prompt.target.name}&apos;s Codex</strong>
          <Badge
            variant="outline"
            className={`status-pill ${promptStatusClass(prompt.status)}`}
          >
            {prompt.status.replaceAll("_", " ")}
          </Badge>
        </div>
        <p>{prompt.prompt}</p>
        <span>
          Requested by {prompt.requester.name} ·{" "}
          {prompt.permission_mode.replaceAll("_", " ")}
          {prompt.attempts.length > 0 &&
            ` · ${prompt.attempts.length} ${prompt.attempts.length === 1 ? "attempt" : "attempts"}`}
        </span>
        {prompt.branch_lease && (
          <div className="prompt-branch">
            <GitBranch size={13} />
            <strong>{prompt.branch_lease.branch}</strong>
            <Badge variant="outline" className="status-idle">
              {prompt.branch_lease.status.replaceAll("_", " ")}
            </Badge>
          </div>
        )}
        {latestAttempt && latestAttempt.changed_files.length > 0 && (
          <div className="prompt-change-evidence">
            <strong>
              {latestAttempt.changed_files.length} changed{" "}
              {latestAttempt.changed_files.length === 1 ? "file" : "files"}
            </strong>
            {latestAttempt.changed_files.map((file) => (
              <div key={file.path}>
                <code>{file.path}</code>
                <span>
                  +{file.additions} −{file.deletions}
                </span>
              </div>
            ))}
          </div>
        )}
        {canDecide && (
          <div className="prompt-actions">
            <Button
              variant="ghost"
              size="sm"
              disabled={busy}
              onClick={() => onDecision(prompt.id, "decline")}
            >
              Decline
            </Button>
            <Button
              size="sm"
              disabled={busy}
              onClick={() => onDecision(prompt.id, "approve")}
            >
              Approve request
            </Button>
          </div>
        )}
        {prompt.target.id === currentMemberId &&
          prompt.permission_mode === "workspace_write" &&
          prompt.status === "approved" &&
          !prompt.branch_lease && (
            <div className="prompt-actions">
              <Button
                variant="secondary"
                size="sm"
                disabled={busy}
                onClick={() => onChooseBranch(prompt)}
              >
                <GitBranch size={14} /> Choose branch
              </Button>
            </div>
          )}
        {prompt.target.id === currentMemberId &&
          ["failed", "cancelled", "interrupted"].includes(prompt.status) && (
            <div className="prompt-actions">
              <Button
                variant="secondary"
                size="sm"
                disabled={busy}
                onClick={() => onRetry(prompt.id)}
              >
                Retry prompt
              </Button>
            </div>
          )}
        {prompt.target.id === currentMemberId &&
          prompt.status === "needs_input" &&
          latestAttempt?.backend === "t3" && (
            <div className="prompt-actions">
              <Button variant="secondary" size="sm" onClick={onOpenAgent}>
                Review in Agent workspace
              </Button>
            </div>
          )}
        {prompt.target.id === currentMemberId &&
          [
            "approved",
            "starting",
            "running",
            "needs_input",
            "cancellation_requested",
          ].includes(prompt.status) && (
            <div className="prompt-actions">
              <Button
                variant="ghost"
                size="sm"
                disabled={
                  busy ||
                  bindingT3Turn ||
                  prompt.status === "cancellation_requested"
                }
                onClick={() => onCancel(prompt.id)}
              >
                {bindingT3Turn
                  ? "Starting in T3…"
                  : prompt.status === "cancellation_requested"
                    ? "Cancelling…"
                    : "Cancel run"}
              </Button>
            </div>
          )}
      </article>
    );
  }
  if (event.kind === "agent_message") {
    return (
      <article className="agent-message">
        <div>
          <Bot size={15} />
          <strong>{event.author?.name || "Codex"}&apos;s Codex</strong>
        </div>
        <p>{event.body}</p>
      </article>
    );
  }
  return (
    <article className="timeline-message">
      <Avatar aria-hidden="true">
        <AvatarFallback>
          {initials(event.author?.name || "Team")}
        </AvatarFallback>
      </Avatar>
      <div>
        <strong>{event.author?.name || "Workspace"}</strong>
        <p>{event.body}</p>
      </div>
      <MessageSquareText size={14} />
    </article>
  );
}
