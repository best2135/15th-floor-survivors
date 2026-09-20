# Codex and T3 Code integration

> Audience: Workspace members and contributors testing local agent flows.

Each member owns one local Codex environment and private checkout. T3 Code
provides threads, permissions, terminals, worktrees, diffs, checkpoints, and
Git actions. The shared FastAPI service coordinates team intent and receives
only approved normalized evidence.

## Use the embedded Agent workspace

Install Codex, Node.js 22.12+, and T3 Code's pinned release on the member's
computer. Start T3 from a checkout:

```sh
npx t3@0.0.40 --port 41235
```

Complete T3's local pairing flow. In 15th Floor, open **Agent workspace** and
enter the loopback T3 URL. The URL remains in that browser or Electron client;
it is not uploaded to FastAPI.

To link a shared Session to an existing T3 thread, issue a scoped local token:

```sh
npx t3@0.0.40 auth session issue --ttl 8h --label "15th Floor" --token-only
```

Paste the token into the Agent workspace bridge field and choose a thread for
the connected repository. The token stays in browser session storage on that
device.

An owner-approved write reserves a server-authoritative branch. Open Agent
workspace to create or confirm its isolated T3 worktree before starting the
prompt. T3 remains responsible for comparison, push, and pull-request actions;
the shared service stores branch, commit, count, freshness, and status evidence
without local paths or raw Git output.

When T3 requests command or file approval, the shared Session displays **Needs
input**. The environment owner resolves the request in T3. Cancellation targets
only the recorded T3 turn and preserves the thread and branch for recovery.

## Connect an existing Codex client through MCP

The compatibility connector uses standalone FastMCP 3. It coordinates work
started in Codex CLI or Codex desktop; it does not create chats or run a
background loop.

From the repository checkout:

```sh
uv sync --locked
uv run python -m backend.connector login --server "https://workspace.example.com"
codex mcp add team-workspace -- uv --directory "$PWD" run python -m backend.connector serve --server "https://workspace.example.com"
```

PowerShell expands `$PWD` before saving the MCP command. Use
`http://localhost:5173` only for same-computer development. The login command
prompts in the terminal, exchanges the human session for a revocable 30-day
agent credential, and stores it through the operating-system credential store.
It never prints the credential or falls back to a plaintext file.

Restart Codex, inspect `/mcp`, and call `check_connection`. The tool returns the
member, workspace, and current work-session state. A coordinator's Codex can
submit a plan draft with `submit_plan`. After human approval and Linear
synchronization, an assigned member calls `claim_task` with the task ID. The
server reserves or reuses the task branch and returns its current context
revision. Read `AGENTS.md`, the context package, and relevant code, then call
`acknowledge_context` before reporting progress or handoff.

Use `report_task_progress`, `report_task_blocker`, and `get_claim_decisions` for
bounded shared state. After refreshing the branch and running verification,
use `handoff_pull_request` with the claim ID, pull-request number, and concise
results. GitHub remains authoritative for review, checks, and merge. A handoff
does not merge automatically.

After handoff, `claim_next_task` may claim one eligible assigned task. If none
is ready, stop; the connector is not an unattended worker.

## Share Codex usage

Usage sharing is a separate local reporter. Pair it on the owning device:

```sh
uv run python -m backend.usage_reporter pair --server https://workspace.example.com --label "My computer"
```

Send one snapshot or keep it fresh:

```sh
uv run python -m backend.usage_reporter heartbeat --server https://workspace.example.com
uv run python -m backend.usage_reporter watch --server https://workspace.example.com
```

Use `--private-usage` to report presence while hiding limits. The reporter sends
only normalized remaining percentages, reset times, availability, and
freshness. It cannot receive prompts or read the repository.

## Reconnect and revoke

Run connector `login` again to replace an agent credential. Reconnection may
resume one durable active claim with its current context; it never replays a
failed write. **Revoke my agent access** in the app rejects future reports from
the old credential without pretending that local editing has stopped.

Keep activity summaries short and free of secrets, source code, private paths,
or full conversations. Windows Credential Manager, Codex CLI, Codex desktop,
and Electron must be verified on real Windows machines using
[the Windows checklist](../windows-electron.md).
