import {
  ExternalLink,
  GitBranch,
  Link2,
  RefreshCw,
  TerminalSquare,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { api } from "@/lib/api";
import type {
  BranchLease,
  CollaborationSession,
  CollaborationSessionSummary,
  PromptRequest,
} from "@/lib/contracts";
import {
  connectT3,
  dispatchT3Prompt,
  interruptT3Prompt,
  t3ThreadUrl,
  waitForT3TurnEnd,
  waitForT3TurnStart,
  type T3Connection,
  type T3ThreadLink,
} from "@/lib/t3";
import type { T3BranchRef } from "@/lib/t3-vcs";

const URL_KEY = "team-workspace:t3-environment-url";
const LINK_KEY = "team-workspace:t3-thread-links";
const DEFAULT_URL = "http://localhost:41235";
const LOOPBACK_HOSTS = new Set(["127.0.0.1", "localhost", "[::1]"]);
type T3PromptStart = {
  attempt_id: string;
  prompt: string;
  permission_mode: "read_only" | "workspace_write";
  status: string;
};
type GitHubConnection = {
  connected: boolean;
  repository: { name: string; default_branch: string } | null;
};
type GitHubBranches = {
  branches: {
    name: string;
    sha: string;
    protected: boolean;
    default: boolean;
  }[];
  fetched_at: string;
};

async function eventFragment(value: string) {
  const digest = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(value),
  );
  return [...new Uint8Array(digest)]
    .slice(0, 8)
    .map((byte) => byte.toString(16).padStart(2, "0"))
    .join("");
}

function environmentUrl(value: string) {
  const url = new URL(value.trim());
  const loopback = LOOPBACK_HOSTS.has(url.hostname);
  if (url.protocol !== "https:" && !(url.protocol === "http:" && loopback)) {
    throw new Error("Use HTTPS, or an HTTP loopback address on this computer.");
  }
  if (loopback && LOOPBACK_HOSTS.has(window.location.hostname)) {
    url.hostname = window.location.hostname;
  }
  return url.origin;
}

function storedLink(sessionId: string | undefined): T3ThreadLink | null {
  if (!sessionId) return null;
  try {
    const value = JSON.parse(localStorage.getItem(LINK_KEY) || "{}")[sessionId];
    if (
      typeof value?.environmentUrl !== "string" ||
      typeof value?.environmentId !== "string" ||
      typeof value?.threadId !== "string" ||
      typeof value?.threadTitle !== "string"
    ) {
      return null;
    }
    return value;
  } catch {
    return null;
  }
}

function saveLink(sessionId: string, link: T3ThreadLink) {
  let links: Record<string, T3ThreadLink> = {};
  try {
    links = JSON.parse(localStorage.getItem(LINK_KEY) || "{}");
  } catch {
    // Replace invalid local data with this verified link.
  }
  localStorage.setItem(
    LINK_KEY,
    JSON.stringify({ ...links, [sessionId]: link }),
  );
}

export function AgentWorkspace({
  session,
  currentMemberId,
}: {
  session?: CollaborationSessionSummary | null;
  currentMemberId: string;
}) {
  const initial = environmentUrl(localStorage.getItem(URL_KEY) || DEFAULT_URL);
  const initialLink = storedLink(session?.id);
  const [draftUrl, setDraftUrl] = useState(initial);
  const [url, setUrl] = useState(initial);
  const [frameUrl, setFrameUrl] = useState(
    initialLink ? t3ThreadUrl(initialLink) : initial,
  );
  const [link, setLink] = useState(initialLink);
  const [connection, setConnection] = useState<T3Connection | null>(null);
  const [sharedSession, setSharedSession] =
    useState<CollaborationSession | null>(null);
  const [expectedRepository, setExpectedRepository] = useState<
    string | null | undefined
  >(undefined);
  const [token, setToken] = useState("");
  const [selectedThreadId, setSelectedThreadId] = useState(
    initialLink?.threadId || "",
  );
  const [reload, setReload] = useState(0);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [leases, setLeases] = useState<BranchLease[]>([]);
  const [branchRefs, setBranchRefs] = useState<T3BranchRef[]>([]);
  const [githubBranches, setGithubBranches] = useState<
    GitHubBranches["branches"]
  >([]);
  const interrupting = useRef(new Set<string>());
  const eligibleThreads = useMemo(
    () =>
      (connection?.threads || []).filter((thread) => {
        if (!expectedRepository) return true;
        return (
          connection?.projects.find(
            (project) => project.id === thread.projectId,
          )?.repository === expectedRepository
        );
      }),
    [connection, expectedRepository],
  );

  useEffect(() => {
    const next = storedLink(session?.id);
    setLink(next);
    setSelectedThreadId(next?.threadId || "");
    setFrameUrl(next ? t3ThreadUrl(next) : url);
  }, [session?.id, url]);

  useEffect(() => {
    if (!session) {
      setSharedSession(null);
      return;
    }
    const load = () =>
      Promise.all([
        api<CollaborationSession>(`/collaboration-sessions/${session.id}`),
        api<BranchLease[]>("/branch-leases"),
      ])
        .then(([nextSession, nextLeases]) => {
          setSharedSession(nextSession);
          setLeases(nextLeases);
        })
        .catch((reason: Error) => setError(reason.message));
    void load();
    const timer = window.setInterval(load, 2000);
    return () => window.clearInterval(timer);
  }, [session]);

  useEffect(() => {
    api<GitHubConnection>("/github/connection")
      .then((github) => {
        setExpectedRepository(
          github.connected && github.repository
            ? github.repository.name.toLowerCase()
            : null,
        );
      })
      .catch((reason: Error) => setError(reason.message));
    api<GitHubBranches>("/github/branches")
      .then((result) => setGithubBranches(result.branches))
      .catch(() => setGithubBranches([]));
  }, []);

  useEffect(() => {
    const savedToken = sessionStorage.getItem(`${URL_KEY}:${url}`);
    if (!savedToken) {
      setConnection(null);
      return;
    }
    connectT3(url, savedToken)
      .then(setConnection)
      .catch(() => {
        sessionStorage.removeItem(`${URL_KEY}:${url}`);
        setConnection(null);
      });
  }, [url]);

  useEffect(() => {
    if (
      !link ||
      !connection ||
      !expectedRepository ||
      eligibleThreads.some((thread) => thread.id === link.threadId)
    ) {
      return;
    }
    setFrameUrl(url);
    setError("The linked T3 thread belongs to another repository.");
  }, [connection, eligibleThreads, expectedRepository, link, url]);

  useEffect(() => {
    if (connection && expectedRepository) void refreshBranches(connection);
  }, [connection?.environmentId, expectedRepository, url]);

  function connectEnvironment() {
    try {
      const next = environmentUrl(draftUrl);
      localStorage.setItem(URL_KEY, next);
      setDraftUrl(next);
      setUrl(next);
      setFrameUrl(next);
      setLoaded(false);
      setReload((value) => value + 1);
      setError("");
    } catch (reason) {
      setError((reason as Error).message);
    }
  }

  async function connectApi() {
    if (!token.trim()) return;
    setBusy(true);
    setError("");
    try {
      const next = await connectT3(url, token.trim());
      sessionStorage.setItem(`${URL_KEY}:${url}`, token.trim());
      setConnection(next);
      setToken("");
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function refreshApi() {
    const savedToken = sessionStorage.getItem(`${URL_KEY}:${url}`);
    if (!savedToken) return;
    setBusy(true);
    setError("");
    try {
      setConnection(await connectT3(url, savedToken));
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function refreshBranches(nextConnection = connection) {
    const bridgeToken = sessionStorage.getItem(`${URL_KEY}:${url}`);
    const project = nextConnection?.projects.find(
      (item) => item.repository === expectedRepository,
    );
    if (!bridgeToken || !project?.workspaceRoot) return;
    try {
      const { listT3Branches } = await import("@/lib/t3-vcs");
      const [local, remote, nextLeases] = await Promise.all([
        listT3Branches({
          environmentUrl: url,
          token: bridgeToken,
          workspaceRoot: project.workspaceRoot,
        }),
        api<GitHubBranches>("/github/branches"),
        api<BranchLease[]>("/branch-leases"),
      ]);
      setBranchRefs(local.refs);
      setGithubBranches(remote.branches);
      setLeases(nextLeases);
    } catch (reason) {
      setError((reason as Error).message);
    }
  }

  async function refreshWorkspace() {
    await Promise.all([refreshApi(), refreshBranches()]);
  }

  function linkSession() {
    if (
      !session ||
      !connection ||
      expectedRepository === undefined ||
      !selectedThreadId
    ) {
      return;
    }
    const thread = eligibleThreads.find((item) => item.id === selectedThreadId);
    if (!thread) return;
    const next = {
      environmentUrl: url,
      environmentId: connection.environmentId,
      threadId: thread.id,
      threadTitle: thread.title,
    };
    saveLink(session.id, next);
    setLink(next);
    setFrameUrl(t3ThreadUrl(next));
    setLoaded(false);
    setReload((value) => value + 1);
  }

  function updateThread(thread: T3Connection["threads"][number]) {
    setConnection((current) =>
      current
        ? {
            ...current,
            threads: current.threads.map((item) =>
              item.id === thread.id ? thread : item,
            ),
          }
        : current,
    );
  }

  async function reportTerminalPrompt(
    prompt: PromptRequest,
    attemptId: string,
    result: Awaited<ReturnType<typeof waitForT3TurnEnd>>,
  ) {
    const status =
      result.state === "completed"
        ? "completed"
        : result.state === "interrupted"
          ? "interrupted"
          : "failed";
    await api(`/prompt-requests/${prompt.id}/t3-events`, "POST", {
      event_key: `t3-${attemptId.slice(0, 12)}-${status}`,
      prompt_request_id: prompt.id,
      attempt_id: attemptId,
      status,
      body:
        status === "completed"
          ? "T3 completed the approved prompt in the linked thread."
          : status === "interrupted"
            ? "The linked T3 prompt was interrupted."
            : "The linked T3 prompt failed.",
      changed_files: result.checkpoint?.files || [],
      checkpoint_ref: result.checkpoint?.checkpointRef || null,
    });
    updateThread(result.thread);
    if (session) {
      setSharedSession(
        await api<CollaborationSession>(
          `/collaboration-sessions/${session.id}`,
        ),
      );
    }
  }

  async function monitorPrompt(
    prompt: PromptRequest,
    attemptId: string,
    bridgeToken: string,
    threadId: string,
    turnId: string,
  ) {
    let waitingFor: string | null = null;
    try {
      await reportTerminalPrompt(
        prompt,
        attemptId,
        await waitForT3TurnEnd(
          url,
          bridgeToken,
          threadId,
          turnId,
          async (thread) => {
            const approval = thread.pendingApprovals[0];
            if (approval?.requestId === waitingFor) return;
            if (approval) {
              waitingFor = approval.requestId;
              await api(`/prompt-requests/${prompt.id}/t3-events`, "POST", {
                event_key: `t3-${attemptId.slice(0, 8)}-wait-${await eventFragment(approval.requestId)}`,
                prompt_request_id: prompt.id,
                attempt_id: attemptId,
                status: "needs_input",
                body: `T3 is waiting for ${approval.requestKind.replaceAll("-", " ")} approval in the linked Agent workspace.`,
                external_turn_id: turnId,
              });
              return;
            }
            if (!waitingFor) return;
            const resolved = waitingFor;
            waitingFor = null;
            await api(`/prompt-requests/${prompt.id}/t3-events`, "POST", {
              event_key: `t3-${attemptId.slice(0, 8)}-resume-${await eventFragment(resolved)}`,
              prompt_request_id: prompt.id,
              attempt_id: attemptId,
              status: "running",
              body: "The owner resolved the T3 approval request.",
              external_turn_id: turnId,
            });
          },
        ),
      );
    } catch (reason) {
      setError((reason as Error).message);
    }
  }

  async function deliverCancellation(prompt: PromptRequest) {
    if (!connection || !link) return;
    const attempt = prompt.attempts.at(-1);
    const bridgeToken = sessionStorage.getItem(`${URL_KEY}:${url}`);
    if (
      !attempt?.external_turn_id ||
      attempt.backend !== "t3" ||
      !bridgeToken ||
      interrupting.current.has(attempt.id)
    ) {
      return;
    }
    interrupting.current.add(attempt.id);
    setError("");
    try {
      await interruptT3Prompt(
        url,
        bridgeToken,
        link.threadId,
        attempt.id,
        attempt.external_turn_id,
      );
      await reportTerminalPrompt(
        prompt,
        attempt.id,
        await waitForT3TurnEnd(
          url,
          bridgeToken,
          link.threadId,
          attempt.external_turn_id,
        ),
      );
    } catch (reason) {
      interrupting.current.delete(attempt.id);
      setError((reason as Error).message);
    }
  }

  async function prepareBranch(lease: BranchLease) {
    if (!connection || !link) return;
    const bridgeToken = sessionStorage.getItem(`${URL_KEY}:${url}`);
    const thread = eligibleThreads.find((item) => item.id === link.threadId);
    const project = thread
      ? connection.projects.find((item) => item.id === thread.projectId)
      : null;
    if (!bridgeToken || !thread || !project?.workspaceRoot) {
      setError("Link this Session to a matching T3 thread first.");
      return;
    }
    const moving = Boolean(
      lease.pending_branch &&
      lease.move_approved_by_id &&
      lease.move_request_key,
    );
    const targetBranch = moving ? lease.pending_branch! : lease.branch;
    const githubBase = githubBranches.find(
      (branch) => branch.name === lease.base_branch,
    );
    const githubHead = githubBranches.find(
      (branch) => branch.name === targetBranch,
    );
    if (!githubBase) {
      setError("Refresh GitHub before preparing this branch.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const { createT3Worktree, readT3BranchStatus } =
        await import("@/lib/t3-vcs");
      const vcsConnection = {
        environmentUrl: url,
        token: bridgeToken,
        workspaceRoot: project.workspaceRoot,
      };
      let evidence;
      if (
        thread.branch === targetBranch &&
        thread.worktreePath &&
        thread.hasWorktree
      ) {
        evidence = await readT3BranchStatus(vcsConnection, thread.worktreePath);
      } else {
        const local = branchRefs.find(
          (branch) => !branch.isRemote && branch.name === targetBranch,
        );
        const remote = branchRefs.find(
          (branch) =>
            branch.isRemote &&
            (branch.name === targetBranch ||
              branch.name.endsWith(`/${targetBranch}`)),
        );
        if (local?.checkedOut) {
          throw new Error(
            "This branch is checked out elsewhere. Link its T3 thread instead.",
          );
        }
        const baseRef =
          branchRefs.find((branch) => branch.isDefault && branch.isRemote) ||
          branchRefs.find((branch) => branch.isDefault);
        if (!local && !remote && !baseRef) {
          throw new Error("T3 could not resolve the approved base branch.");
        }
        evidence = await createT3Worktree(vcsConnection, {
          threadId: thread.id,
          branch: targetBranch,
          sourceRef: local?.name || remote?.name || baseRef!.name,
          baseBranch: lease.base_branch,
          createBranch: !local,
          expectedBranch: thread.branch,
        });
      }
      const confirmed = await api<BranchLease>(
        `/branch-leases/${lease.id}/${moving ? "move-confirmation" : "confirm"}`,
        "POST",
        {
          confirmation_key: moving
            ? `move-${lease.move_request_key}`
            : `confirm-${lease.id.replaceAll("-", "").slice(0, 20)}`,
          environment_key: connection.environmentId,
          base_commit: githubBase.sha,
          head_commit: (githubHead || githubBase).sha,
          ahead_count: evidence.aheadCount,
          behind_count: evidence.behindCount,
          clean: evidence.clean,
        },
      );
      setLeases((current) =>
        current.map((item) => (item.id === confirmed.id ? confirmed : item)),
      );
      await refreshApi();
      if (session) {
        setSharedSession(
          await api<CollaborationSession>(
            `/collaboration-sessions/${session.id}`,
          ),
        );
      }
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function runPrompt(prompt: PromptRequest) {
    if (!connection || !link) return;
    const bridgeToken = sessionStorage.getItem(`${URL_KEY}:${url}`);
    const thread = eligibleThreads.find((item) => item.id === link.threadId);
    if (!bridgeToken || !thread) return;
    setBusy(true);
    setError("");
    let dispatched = false;
    let start: T3PromptStart | null = null;
    try {
      const started = await api<T3PromptStart>(
        `/prompt-requests/${prompt.id}/t3-start`,
        "POST",
        {
          start_key: `t3-${prompt.id.replaceAll("-", "").slice(0, 32)}`,
        },
      );
      start = started;
      if (!["starting", "running"].includes(started.status)) {
        throw new Error("This T3 attempt has already stopped.");
      }
      await dispatchT3Prompt(url, bridgeToken, thread, {
        attemptId: started.attempt_id,
        prompt: started.prompt,
        permissionMode: started.permission_mode,
      });
      dispatched = true;
      const provider = await waitForT3TurnStart(
        url,
        bridgeToken,
        thread.id,
        thread.latestTurn?.turnId || null,
      );
      updateThread(provider.thread);
      await api(`/prompt-requests/${prompt.id}/t3-events`, "POST", {
        event_key: `t3-${started.attempt_id.slice(0, 12)}-running`,
        prompt_request_id: prompt.id,
        attempt_id: started.attempt_id,
        status: "running",
        body: "T3 accepted the approved prompt in the linked thread.",
        external_turn_id: provider.turn.turnId,
      });
      void monitorPrompt(
        prompt,
        started.attempt_id,
        bridgeToken,
        thread.id,
        provider.turn.turnId,
      );
      if (session) {
        setSharedSession(
          await api<CollaborationSession>(
            `/collaboration-sessions/${session.id}`,
          ),
        );
      }
    } catch (reason) {
      if (start?.attempt_id && start.status === "starting" && !dispatched) {
        await api(`/prompt-requests/${prompt.id}/t3-events`, "POST", {
          event_key: `t3-${start.attempt_id.slice(0, 12)}-failed`,
          prompt_request_id: prompt.id,
          attempt_id: start.attempt_id,
          status: "failed",
          body: "T3 could not start the approved prompt.",
        }).catch(() => undefined);
      }
      setError(
        dispatched
          ? "T3 is running, but the shared Session has not confirmed it yet. Retry to reconcile."
          : (reason as Error).message,
      );
    } finally {
      setBusy(false);
    }
  }

  const projectById = new Map(
    connection?.projects.map((project) => [project.id, project.title]) || [],
  );
  const pendingLeases = leases.filter(
    (lease) =>
      lease.owner.id === currentMemberId &&
      (["reserved", "reassigned", "needs_attention"].includes(lease.status) ||
        Boolean(lease.pending_branch && lease.move_approved_by_id)),
  );
  const runnablePrompts = (sharedSession?.prompt_requests || []).filter(
    (prompt) =>
      prompt.target.id === currentMemberId &&
      (prompt.permission_mode === "read_only" ||
        prompt.branch_lease?.status === "active") &&
      (prompt.status === "approved" ||
        (prompt.status === "starting" &&
          prompt.attempts.at(-1)?.backend === "t3")),
  );
  const cancellation = (sharedSession?.prompt_requests || []).find(
    (prompt) =>
      prompt.target.id === currentMemberId &&
      prompt.status === "cancellation_requested" &&
      prompt.attempts.at(-1)?.backend === "t3",
  );

  useEffect(() => {
    if (cancellation) void deliverCancellation(cancellation);
  }, [cancellation, connection, link]);

  return (
    <div className="agent-workspace-page">
      <header className="agent-workspace-header">
        <div>
          <div className="agent-workspace-title">
            <TerminalSquare size={18} />
            <h1>Agent workspace</h1>
            <Badge variant="outline">T3 Code</Badge>
            {link &&
              (!connection ||
                eligibleThreads.some(
                  (thread) => thread.id === link.threadId,
                )) && <Badge className="status-joined">Session linked</Badge>}
          </div>
          <p>
            {session
              ? `Connect “${session.title}” to a private T3 thread on this computer.`
              : "Your private Codex threads, terminals, worktrees, diffs, and checkpoints stay on this computer."}
          </p>
        </div>
        <Button
          variant="secondary"
          size="sm"
          onClick={() => window.open(frameUrl, "_blank", "noopener,noreferrer")}
        >
          Open separately <ExternalLink size={14} />
        </Button>
      </header>
      <div className="agent-workspace-controls">
        <div className="agent-workspace-connection">
          <Input
            aria-label="T3 Code environment URL"
            value={draftUrl}
            onChange={(event) => setDraftUrl(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") connectEnvironment();
            }}
          />
          <Button variant="secondary" onClick={connectEnvironment}>
            Connect
          </Button>
          <Button
            variant="ghost"
            size="icon"
            aria-label="Reload Agent workspace"
            onClick={() => {
              setLoaded(false);
              setReload((value) => value + 1);
            }}
          >
            <RefreshCw size={15} />
          </Button>
          <Badge variant="outline" className={loaded ? "status-joined" : ""}>
            {loaded ? "Opened" : "Loading"}
          </Badge>
        </div>
        {session && !connection && (
          <div className="t3-api-connect">
            <Input
              type="password"
              aria-label="T3 bridge token"
              placeholder="Paste a local T3 bridge token"
              value={token}
              onChange={(event) => setToken(event.target.value)}
            />
            <Button disabled={busy || !token.trim()} onClick={connectApi}>
              Link T3 API
            </Button>
          </div>
        )}
        {session && connection && expectedRepository !== undefined && (
          <div className="t3-session-link">
            <Select
              value={selectedThreadId}
              onValueChange={setSelectedThreadId}
            >
              <SelectTrigger aria-label="T3 thread">
                <SelectValue placeholder="Choose a T3 thread" />
              </SelectTrigger>
              <SelectContent>
                {eligibleThreads.map((thread) => (
                  <SelectItem key={thread.id} value={thread.id}>
                    {thread.title} ·{" "}
                    {projectById.get(thread.projectId) || "Project"}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button
              disabled={!selectedThreadId}
              onClick={linkSession}
              variant="secondary"
            >
              <Link2 size={14} /> Link session
            </Button>
            <Button
              variant="ghost"
              size="icon"
              aria-label="Refresh T3 threads"
              disabled={busy}
              onClick={refreshWorkspace}
            >
              <RefreshCw size={15} />
            </Button>
            {eligibleThreads.length === 0 && (
              <span>Create a thread in T3, then refresh.</span>
            )}
          </div>
        )}
        {session && expectedRepository === null && (
          <p className="t3-repository-note">
            Connect GitHub to verify that the linked T3 thread belongs to this
            project.
          </p>
        )}
        {session && expectedRepository && (
          <p className="t3-repository-note">
            Showing T3 threads for <strong>{expectedRepository}</strong>.
          </p>
        )}
        {session && connection && link && pendingLeases.length > 0 && (
          <div className="t3-runnable-prompts branch-preparation">
            <span>Prepare branch</span>
            {pendingLeases.map((lease) => (
              <Button
                key={lease.id}
                variant="secondary"
                disabled={busy}
                onClick={() => prepareBranch(lease)}
              >
                <GitBranch size={14} /> {lease.branch}
              </Button>
            ))}
          </div>
        )}
        {session &&
          connection &&
          expectedRepository !== undefined &&
          link &&
          eligibleThreads.some((thread) => thread.id === link.threadId) &&
          runnablePrompts.length > 0 && (
            <div className="t3-runnable-prompts">
              <span>Approved for your Codex</span>
              {runnablePrompts.map((prompt) => (
                <Button
                  key={prompt.id}
                  variant="secondary"
                  disabled={busy}
                  onClick={() => runPrompt(prompt)}
                >
                  Run “{prompt.prompt}”
                </Button>
              ))}
            </div>
          )}
        {error && (
          <p className="agent-workspace-error error" role="alert">
            {error}
          </p>
        )}
      </div>
      <div className="agent-workspace-frame">
        <iframe
          key={`${frameUrl}-${reload}`}
          src={frameUrl}
          title="Local T3 Code agent workspace"
          sandbox="allow-scripts allow-same-origin allow-forms allow-downloads allow-popups allow-popups-to-escape-sandbox"
          allow="clipboard-read; clipboard-write; fullscreen"
          onLoad={() => setLoaded(true)}
        />
      </div>
      <p className="agent-workspace-note">
        {connection
          ? "The Session link and T3 token stay on this device."
          : "For Session linking, run "}
        {!connection && (
          <code>
            npx t3@0.0.40 auth session issue --ttl 8h --label &quot;15th
            Floor&quot; --token-only
          </code>
        )}
      </p>
    </div>
  );
}
