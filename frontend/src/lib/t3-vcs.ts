import * as Effect from "effect/Effect";
import * as Layer from "effect/Layer";
import * as Schema from "effect/Schema";
import * as Stream from "effect/Stream";
import * as Rpc from "effect/unstable/rpc/Rpc";
import * as RpcClient from "effect/unstable/rpc/RpcClient";
import * as RpcGroup from "effect/unstable/rpc/RpcGroup";
import * as RpcSerialization from "effect/unstable/rpc/RpcSerialization";
import * as Socket from "effect/unstable/socket/Socket";

export type T3BranchRef = {
  name: string;
  current: boolean;
  isDefault: boolean;
  isRemote: boolean;
  remoteName?: string;
  checkedOut: boolean;
};

export type T3BranchList = {
  refs: T3BranchRef[];
  isRepo: boolean;
  hasPrimaryRemote: boolean;
  nextCursor: number | null;
  totalCount: number;
};

export type T3VcsConnection = {
  environmentUrl: string;
  token: string;
  workspaceRoot: string;
};

export type T3CheckoutEvidence = {
  branch: string;
  checkedOut: boolean;
  clean: boolean;
  aheadCount: number;
  behindCount: number;
};

export type T3PublishEvidence = {
  branch: string | null;
  commitSha: string | null;
  pullRequestUrl: string | null;
  pullRequestNumber: number | null;
};

function object(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

export function parseVcsRefs(value: unknown): T3BranchList {
  if (
    !object(value) ||
    !Array.isArray(value.refs) ||
    typeof value.isRepo !== "boolean" ||
    typeof value.hasPrimaryRemote !== "boolean" ||
    !(
      value.nextCursor === null ||
      (typeof value.nextCursor === "number" && value.nextCursor >= 0)
    ) ||
    typeof value.totalCount !== "number" ||
    value.totalCount < 0
  ) {
    throw new Error("T3 returned invalid branch data.");
  }
  const refs = value.refs.map((item): T3BranchRef => {
    if (
      !object(item) ||
      typeof item.name !== "string" ||
      typeof item.current !== "boolean" ||
      typeof item.isDefault !== "boolean" ||
      !(item.isRemote === undefined || typeof item.isRemote === "boolean") ||
      !(item.remoteName === undefined || typeof item.remoteName === "string") ||
      !(item.worktreePath === null || typeof item.worktreePath === "string")
    ) {
      throw new Error("T3 returned invalid branch data.");
    }
    return {
      name: item.name,
      current: item.current,
      isDefault: item.isDefault,
      isRemote: item.isRemote === true,
      ...(item.remoteName ? { remoteName: item.remoteName } : {}),
      checkedOut: item.worktreePath !== null,
    };
  });
  return {
    refs,
    isRepo: value.isRepo,
    hasPrimaryRemote: value.hasPrimaryRemote,
    nextCursor: value.nextCursor,
    totalCount: value.totalCount,
  };
}

const VcsRef = Schema.Struct({
  name: Schema.String,
  isRemote: Schema.optional(Schema.Boolean),
  remoteName: Schema.optional(Schema.String),
  current: Schema.Boolean,
  isDefault: Schema.Boolean,
  worktreePath: Schema.NullOr(Schema.String),
});

const VcsListRefsResult = Schema.Struct({
  refs: Schema.Array(VcsRef),
  isRepo: Schema.Boolean,
  hasPrimaryRemote: Schema.Boolean,
  nextCursor: Schema.NullOr(Schema.Number),
  totalCount: Schema.Number,
});

const VcsListRefs = Rpc.make("vcs.listRefs", {
  payload: Schema.Struct({
    cwd: Schema.String,
    query: Schema.optional(Schema.String),
    cursor: Schema.optional(Schema.Number),
    includeMatchingRemoteRefs: Schema.optional(Schema.Boolean),
    refKind: Schema.optional(Schema.Literals(["all", "local", "remote"])),
    refresh: Schema.optional(Schema.Boolean),
    limit: Schema.optional(Schema.Number),
  }),
  success: VcsListRefsResult,
  error: Schema.Unknown,
});

const VcsCreateWorktree = Rpc.make("vcs.createWorktree", {
  payload: Schema.Struct({
    cwd: Schema.String,
    refName: Schema.String,
    newRefName: Schema.optional(Schema.String),
    baseRefName: Schema.optional(Schema.String),
    path: Schema.NullOr(Schema.String),
  }),
  success: Schema.Struct({
    worktree: Schema.Struct({
      path: Schema.String,
      refName: Schema.String,
    }),
  }),
  error: Schema.Unknown,
});

const VcsStatusResult = Schema.Struct({
  isRepo: Schema.Boolean,
  hasPrimaryRemote: Schema.Boolean,
  isDefaultRef: Schema.Boolean,
  refName: Schema.NullOr(Schema.String),
  hasWorkingTreeChanges: Schema.Boolean,
  workingTree: Schema.Struct({
    files: Schema.Array(
      Schema.Struct({
        path: Schema.String,
        insertions: Schema.Number,
        deletions: Schema.Number,
      }),
    ),
    insertions: Schema.Number,
    deletions: Schema.Number,
  }),
  hasUpstream: Schema.Boolean,
  aheadCount: Schema.Number,
  behindCount: Schema.Number,
  aheadOfDefaultCount: Schema.optional(Schema.Number),
  pr: Schema.NullOr(Schema.Unknown),
});

const VcsRefreshStatus = Rpc.make("vcs.refreshStatus", {
  payload: Schema.Struct({ cwd: Schema.String }),
  success: VcsStatusResult,
  error: Schema.Unknown,
});

const GitRunStackedAction = Rpc.make("git.runStackedAction", {
  payload: Schema.Struct({
    actionId: Schema.String,
    cwd: Schema.String,
    action: Schema.Literals([
      "commit",
      "push",
      "create_pr",
      "commit_push",
      "commit_push_pr",
    ]),
    commitMessage: Schema.optional(Schema.String),
    featureBranch: Schema.optional(Schema.Boolean),
    filePaths: Schema.optional(Schema.Array(Schema.String)),
  }),
  success: Schema.Unknown,
  error: Schema.Unknown,
  stream: true,
});

const VcsRpcGroup = RpcGroup.make(
  VcsListRefs,
  VcsCreateWorktree,
  VcsRefreshStatus,
  GitRunStackedAction,
);
const makeVcsClient = RpcClient.make(VcsRpcGroup);

async function webSocketUrl(connection: T3VcsConnection): Promise<string> {
  const response = await fetch(
    `${connection.environmentUrl}/api/auth/websocket-ticket`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${connection.token}` },
    },
  );
  const value = (await response.json().catch(() => null)) as unknown;
  if (!response.ok || !object(value) || typeof value.ticket !== "string") {
    throw new Error("T3 could not authorize version control.");
  }
  const url = new URL(connection.environmentUrl);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.pathname = "/ws";
  url.search = "";
  url.hash = "";
  url.searchParams.set("wsTicket", value.ticket);
  url.searchParams.set("clientSurface", "web");
  url.searchParams.set("connectionMethod", "direct");
  return url.toString();
}

async function withVcsClient<A>(
  connection: T3VcsConnection,
  operation: (
    client: Effect.Success<typeof makeVcsClient>,
  ) => Effect.Effect<A, unknown>,
): Promise<A> {
  const socketUrl = await webSocketUrl(connection);
  const socket = Socket.layerWebSocket(socketUrl).pipe(
    Layer.provide(Socket.layerWebSocketConstructorGlobal),
  );
  const protocol = Layer.effect(
    RpcClient.Protocol,
    RpcClient.makeProtocolSocket({ retryTransientErrors: false }),
  ).pipe(Layer.provide(Layer.mergeAll(socket, RpcSerialization.layerJson)));
  return Effect.runPromise(
    Effect.scoped(
      Effect.gen(function* () {
        const context = yield* Layer.build(protocol);
        const client = yield* makeVcsClient.pipe(Effect.provide(context));
        return yield* operation(client);
      }),
    ),
  );
}

export async function listT3Branches(
  connection: T3VcsConnection,
  query = "",
): Promise<T3BranchList> {
  const result = await withVcsClient(connection, (client) =>
    client["vcs.listRefs"]({
      cwd: connection.workspaceRoot,
      ...(query ? { query } : {}),
      includeMatchingRemoteRefs: true,
      refKind: "all",
      refresh: true,
      limit: 200,
    }),
  );
  return parseVcsRefs(result);
}

export async function createT3Worktree(
  connection: T3VcsConnection,
  input: {
    threadId: string;
    branch: string;
    sourceRef: string;
    baseBranch: string;
    createBranch: boolean;
    expectedBranch: string | null;
  },
): Promise<T3CheckoutEvidence> {
  const result = await withVcsClient(connection, (client) =>
    Effect.gen(function* () {
      const checkout = yield* client["vcs.createWorktree"]({
        cwd: connection.workspaceRoot,
        refName: input.sourceRef,
        ...(input.createBranch ? { newRefName: input.branch } : {}),
        ...(input.createBranch ? { baseRefName: input.baseBranch } : {}),
        path: null,
      });
      const status = yield* client["vcs.refreshStatus"]({
        cwd: checkout.worktree.path,
      });
      return { checkout, status };
    }),
  );
  const response = await fetch(
    `${connection.environmentUrl}/api/orchestration/dispatch`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${connection.token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        type: "thread.meta.update",
        commandId: crypto.randomUUID(),
        threadId: input.threadId,
        branch: result.checkout.worktree.refName,
        expectedBranch: input.expectedBranch,
        worktreePath: result.checkout.worktree.path,
      }),
    },
  );
  if (!response.ok) {
    throw new Error("T3 created the worktree but could not link this thread.");
  }
  return {
    branch: result.checkout.worktree.refName,
    checkedOut: true,
    clean: !result.status.hasWorkingTreeChanges,
    aheadCount: result.status.aheadCount,
    behindCount: result.status.behindCount,
  };
}

export async function readT3BranchStatus(
  connection: T3VcsConnection,
  cwd: string,
): Promise<T3CheckoutEvidence> {
  const status = await withVcsClient(connection, (client) =>
    client["vcs.refreshStatus"]({ cwd }),
  );
  if (!status.refName) throw new Error("T3 is not on a branch.");
  return {
    branch: status.refName,
    checkedOut: true,
    clean: !status.hasWorkingTreeChanges,
    aheadCount: status.aheadCount,
    behindCount: status.behindCount,
  };
}

export function parseGitActionEvents(
  events: readonly unknown[],
): T3PublishEvidence {
  const failed = events.find(
    (event) => object(event) && event.kind === "action_failed",
  );
  if (object(failed)) {
    throw new Error(
      typeof failed.message === "string"
        ? failed.message
        : "T3 could not publish this branch.",
    );
  }
  let finished: unknown;
  for (let index = events.length - 1; index >= 0; index -= 1) {
    const event = events[index];
    if (object(event) && event.kind === "action_finished") {
      finished = event;
      break;
    }
  }
  if (!object(finished) || !object(finished.result)) {
    throw new Error("T3 returned invalid publish evidence.");
  }
  const result = finished.result;
  const commit = object(result.commit) ? result.commit : null;
  const push = object(result.push) ? result.push : null;
  const pr = object(result.pr) ? result.pr : null;
  return {
    branch: push && typeof push.branch === "string" ? push.branch : null,
    commitSha:
      commit && typeof commit.commitSha === "string" ? commit.commitSha : null,
    pullRequestUrl: pr && typeof pr.url === "string" ? pr.url : null,
    pullRequestNumber: pr && typeof pr.number === "number" ? pr.number : null,
  };
}

export async function publishT3Branch(
  connection: T3VcsConnection,
  input: { actionId: string; action: "push" | "create_pr" },
): Promise<T3PublishEvidence> {
  const events = await withVcsClient(connection, (client) =>
    client["git.runStackedAction"]({
      actionId: input.actionId,
      cwd: connection.workspaceRoot,
      action: input.action,
      featureBranch: false,
    }).pipe(Stream.runCollect),
  );
  return parseGitActionEvents(events);
}
