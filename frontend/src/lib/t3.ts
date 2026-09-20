export type T3Project = {
  id: string;
  title: string;
  repository: string | null;
  workspaceRoot: string | null;
};

type T3TurnState = "running" | "interrupted" | "completed" | "error";
export type T3Checkpoint = {
  turnId: string;
  checkpointRef: string;
  status: "ready" | "missing" | "error";
  files: {
    path: string;
    kind: string;
    additions: number;
    deletions: number;
  }[];
};
export type T3PendingApproval = {
  requestId: string;
  requestKind: "command" | "file-read" | "file-change" | "mcp-elicitation";
};

export type T3Thread = {
  id: string;
  projectId: string;
  title: string;
  interactionMode: "default" | "plan";
  branch: string | null;
  hasWorktree: boolean;
  worktreePath: string | null;
  latestTurn: {
    turnId: string;
    state: T3TurnState;
  } | null;
  checkpoints: T3Checkpoint[];
  pendingApprovals: T3PendingApproval[];
};

export type T3Snapshot = {
  projects: T3Project[];
  threads: T3Thread[];
};

export type T3Connection = T3Snapshot & {
  environmentId: string;
};

export type T3ThreadLink = {
  environmentUrl: string;
  environmentId: string;
  threadId: string;
  threadTitle: string;
};

function object(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function projects(value: unknown): T3Project[] {
  if (!Array.isArray(value))
    throw new Error("T3 returned invalid workspace data.");
  return value.map((item) => {
    if (
      !object(item) ||
      typeof item.id !== "string" ||
      typeof item.title !== "string"
    ) {
      throw new Error("T3 returned invalid workspace data.");
    }
    const identity = object(item.repositoryIdentity)
      ? item.repositoryIdentity
      : null;
    const repository =
      identity &&
      typeof identity.owner === "string" &&
      typeof identity.name === "string"
        ? `${identity.owner}/${identity.name}`.toLowerCase()
        : identity && typeof identity.canonicalKey === "string"
          ? identity.canonicalKey.split("/").slice(-2).join("/").toLowerCase()
          : null;
    return {
      id: item.id,
      title: item.title,
      repository,
      workspaceRoot:
        typeof item.workspaceRoot === "string" ? item.workspaceRoot : null,
    };
  });
}

function threads(value: unknown): T3Thread[] {
  if (!Array.isArray(value))
    throw new Error("T3 returned invalid workspace data.");
  return value.map((item) => {
    if (
      !object(item) ||
      typeof item.id !== "string" ||
      typeof item.projectId !== "string" ||
      typeof item.title !== "string" ||
      !["default", "plan"].includes(String(item.interactionMode))
    ) {
      throw new Error("T3 returned invalid workspace data.");
    }
    let latestTurn: T3Thread["latestTurn"] = null;
    if (object(item.latestTurn)) {
      const state = String(item.latestTurn.state);
      if (
        typeof item.latestTurn.turnId !== "string" ||
        !["running", "interrupted", "completed", "error"].includes(state)
      ) {
        throw new Error("T3 returned invalid workspace data.");
      }
      latestTurn = {
        turnId: item.latestTurn.turnId,
        state: state as T3TurnState,
      };
    }
    const checkpoints = Array.isArray(item.checkpoints)
      ? item.checkpoints.map((checkpoint) => {
          if (
            !object(checkpoint) ||
            typeof checkpoint.turnId !== "string" ||
            typeof checkpoint.checkpointRef !== "string" ||
            !["ready", "missing", "error"].includes(
              String(checkpoint.status),
            ) ||
            !Array.isArray(checkpoint.files)
          ) {
            throw new Error("T3 returned invalid checkpoint data.");
          }
          const files = checkpoint.files.map((file) => {
            if (
              !object(file) ||
              typeof file.path !== "string" ||
              typeof file.kind !== "string" ||
              typeof file.additions !== "number" ||
              typeof file.deletions !== "number"
            ) {
              throw new Error("T3 returned invalid checkpoint data.");
            }
            return {
              path: file.path,
              kind: file.kind,
              additions: file.additions,
              deletions: file.deletions,
            };
          });
          return {
            turnId: checkpoint.turnId,
            checkpointRef: checkpoint.checkpointRef,
            status: checkpoint.status as T3Checkpoint["status"],
            files,
          };
        })
      : [];
    const pendingApprovals = new Map<string, T3PendingApproval>();
    const closedApprovals = new Set<string>();
    if (Array.isArray(item.activities)) {
      for (const activity of item.activities) {
        if (!object(activity) || !object(activity.payload)) continue;
        const requestId = activity.payload.requestId;
        if (typeof requestId !== "string") continue;
        if (activity.kind === "approval.resolved") {
          closedApprovals.add(requestId);
          pendingApprovals.delete(requestId);
          continue;
        }
        if (
          activity.kind !== "approval.requested" ||
          closedApprovals.has(requestId)
        ) {
          continue;
        }
        const requestKind = String(activity.payload.requestKind);
        if (
          !["command", "file-read", "file-change", "mcp-elicitation"].includes(
            requestKind,
          )
        ) {
          continue;
        }
        pendingApprovals.set(requestId, {
          requestId,
          requestKind: requestKind as T3PendingApproval["requestKind"],
        });
      }
    }
    return {
      id: item.id,
      projectId: item.projectId,
      title: item.title,
      interactionMode: item.interactionMode as T3Thread["interactionMode"],
      branch: typeof item.branch === "string" ? item.branch : null,
      hasWorktree: typeof item.worktreePath === "string",
      worktreePath:
        typeof item.worktreePath === "string" ? item.worktreePath : null,
      latestTurn,
      checkpoints,
      pendingApprovals: [...pendingApprovals.values()],
    };
  });
}

async function json(url: string, token?: string) {
  const response = await fetch(url, {
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
  });
  if (!response.ok) throw new Error("T3 rejected this local connection.");
  return response.json() as Promise<unknown>;
}

export async function connectT3(
  environmentUrl: string,
  token: string,
): Promise<T3Connection> {
  const [descriptor, snapshot] = await Promise.all([
    json(`${environmentUrl}/.well-known/t3/environment`),
    json(`${environmentUrl}/api/orchestration/snapshot`, token),
  ]);
  if (
    !object(descriptor) ||
    typeof descriptor.environmentId !== "string" ||
    !object(snapshot)
  ) {
    throw new Error("T3 returned invalid environment data.");
  }
  return {
    environmentId: descriptor.environmentId,
    projects: projects(snapshot.projects),
    threads: threads(snapshot.threads),
  };
}

export async function readT3Thread(
  environmentUrl: string,
  token: string,
  threadId: string,
) {
  const detail = await json(
    `${environmentUrl}/api/orchestration/threads/${encodeURIComponent(threadId)}`,
    token,
  );
  if (!object(detail)) throw new Error("T3 returned invalid thread data.");
  const parsed = threads([detail.thread])[0];
  if (!parsed) throw new Error("T3 did not return the linked thread.");
  return parsed;
}

export function t3ThreadUrl(link: T3ThreadLink) {
  return `${link.environmentUrl}/${encodeURIComponent(link.environmentId)}/${encodeURIComponent(link.threadId)}`;
}

async function dispatchT3Command(
  environmentUrl: string,
  token: string,
  command: Record<string, unknown>,
) {
  const response = await fetch(`${environmentUrl}/api/orchestration/dispatch`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(command),
  });
  if (!response.ok) throw new Error("T3 rejected the requested action.");
}

export async function dispatchT3Prompt(
  environmentUrl: string,
  token: string,
  thread: T3Thread,
  input: {
    attemptId: string;
    prompt: string;
    permissionMode: "read_only" | "workspace_write";
  },
) {
  const prompt =
    input.permissionMode === "read_only"
      ? `Read-only request: do not modify files or repository state.\n\n${input.prompt}`
      : input.prompt;
  await dispatchT3Command(environmentUrl, token, {
    type: "thread.turn.start",
    commandId: input.attemptId,
    threadId: thread.id,
    message: {
      messageId: input.attemptId,
      role: "user",
      text: prompt,
      attachments: [],
    },
    runtimeMode: "approval-required",
    interactionMode: thread.interactionMode,
    createdAt: new Date().toISOString(),
  });
}

export async function interruptT3Prompt(
  environmentUrl: string,
  token: string,
  threadId: string,
  attemptId: string,
  turnId: string | undefined,
) {
  await dispatchT3Command(environmentUrl, token, {
    type: "thread.turn.interrupt",
    commandId: `cancel-${attemptId}`,
    threadId,
    ...(turnId ? { turnId } : {}),
    createdAt: new Date().toISOString(),
  });
}

export async function waitForT3TurnStart(
  environmentUrl: string,
  token: string,
  threadId: string,
  previousTurnId: string | null,
) {
  for (let attempt = 0; attempt < 60; attempt += 1) {
    await new Promise((resolve) => window.setTimeout(resolve, 1000));
    const thread = await readT3Thread(environmentUrl, token, threadId);
    const turn = thread?.latestTurn;
    if (turn && turn.turnId !== previousTurnId) return { thread, turn };
  }
  throw new Error("T3 did not expose the dispatched turn.");
}

export async function waitForT3TurnEnd(
  environmentUrl: string,
  token: string,
  threadId: string,
  turnId: string,
  onThread?: (thread: T3Thread) => void | Promise<void>,
) {
  let completedWithoutCheckpoint = 0;
  for (let attempt = 0; attempt < 600; attempt += 1) {
    await new Promise((resolve) => window.setTimeout(resolve, 1000));
    const thread = await readT3Thread(environmentUrl, token, threadId);
    await onThread?.(thread);
    const turn = thread?.latestTurn;
    if (!turn || turn.turnId !== turnId || turn.state === "running") continue;
    const checkpoint = thread.checkpoints.find(
      (item) => item.turnId === turn.turnId && item.status === "ready",
    );
    if (turn.state === "completed" && !checkpoint) {
      completedWithoutCheckpoint += 1;
      if (completedWithoutCheckpoint < 10) continue;
    }
    return { thread, state: turn.state, checkpoint: checkpoint || null };
  }
  throw new Error("T3 has not confirmed the turn outcome yet.");
}
