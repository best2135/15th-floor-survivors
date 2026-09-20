import assert from "node:assert/strict";
import { test } from "node:test";

import { parseGitActionEvents, parseVcsRefs } from "./t3-vcs.ts";

test("rejects malformed VCS refs", () => {
  assert.throws(
    () => parseVcsRefs({ refs: [{ name: 7 }] }),
    /T3 returned invalid branch data/,
  );
});

test("does not expose worktree paths", () => {
  const result = parseVcsRefs({
    refs: [
      {
        name: "codex/app-3-branch",
        current: false,
        isDefault: false,
        isRemote: true,
        remoteName: "origin",
        worktreePath: "/private/path",
      },
    ],
    isRepo: true,
    hasPrimaryRemote: true,
    nextCursor: null,
    totalCount: 1,
  });
  assert.deepEqual(result.refs[0], {
    name: "codex/app-3-branch",
    current: false,
    isDefault: false,
    isRemote: true,
    remoteName: "origin",
    checkedOut: true,
  });
});

test("returns bounded publish evidence", () => {
  assert.deepEqual(
    parseGitActionEvents([
      {
        kind: "action_finished",
        result: {
          commit: { commitSha: "a".repeat(40) },
          push: { branch: "codex/app-3-branch" },
          pr: { number: 42, url: "https://github.com/example/project/pull/42" },
          toast: { description: "private output" },
        },
      },
    ]),
    {
      branch: "codex/app-3-branch",
      commitSha: "a".repeat(40),
      pullRequestUrl: "https://github.com/example/project/pull/42",
      pullRequestNumber: 42,
    },
  );
});
