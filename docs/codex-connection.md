# Connect an existing Codex client

The server uses standalone FastMCP 3. This connector is for a member who has already joined the workspace. It exposes connection, planning, claiming, context acknowledgment, task reporting, decision retrieval, and review handoff tools. It does not create Codex chats or run a background work loop.

## Windows setup

Install Codex/Codex CLI, Python 3.12+, and uv. Open PowerShell in your checkout of this repository and run `uv sync --locked`.

Replace the example origin below with the shared HTTPS address of your workspace. For testing on the same computer, `http://localhost:5173` is also supported. The frontend must forward `/api` to the shared backend, as the local Vite configuration does.

```powershell
uv run python -m backend.connector login --server "https://workspace.example.com"
codex mcp add team-workspace -- uv --directory "$PWD" run python -m backend.connector serve --server "https://workspace.example.com"
```

The login command prompts for your workspace email and password in the terminal. It exchanges the human login session for a revocable, 30-day agent credential, stores that credential using Python keyring (Windows Credential Manager by default), and signs out the temporary human session. It never prints the credential or writes it into the Codex command. Run this in an interactive terminal; do not paste your password into an agent conversation.

The second command stores an absolute checkout directory after PowerShell expands `$PWD`. Keep that checkout available. If the OS credential store is unavailable, setup fails; there is no plaintext-file fallback. Credentials are associated with the exact workspace origin, so use the same origin for login and serve.

Restart Codex to load the connector. In Codex CLI, check `/mcp` for `team-workspace`; then ask Codex to use `check_connection`. It should return your member name, workspace, and work-session identifier. Ask it to call `report_activity` with a short work update. Refresh the web team's Work sessions section and confirm your report appears. Repeat with the existing Codex desktop interface.

After reconnecting, `check_connection` also rebinds the member's single active claim to the new work session and returns its current context and coordination decisions. It does not replay failed writes. If reassignment invalidated the old claim, no claim is resumed.

The coordinator's Codex can use `submit_plan` to create a dependency-aware draft for human review. After a coordinator approves and synchronizes a plan, an assigned member's Codex uses `claim_task` with the task ID plus its branch and worktree references. Unmerged prerequisites block the claim unless the coordinator approved an early start against a shared contract. The returned context package identifies its revision and points the agent to `AGENTS.md`. After reading that package, the repository instructions, and relevant local code, the same session calls `acknowledge_context` with the returned claim and context revision IDs.

For acknowledged claims, use `report_task_progress` for concise progress and `report_task_blocker` for implementation, scope, or contract blockers. Changed-file and contract references produce overlap warnings without uploading file contents. Scope and contract blockers enter the coordinator's decision queue and keep affected context unavailable until reassessment. Use `get_claim_decisions` to retrieve open questions and durable resolutions.

Task details let the coordinator check the current Linear issue for substantive requirement, owner, and dependency changes. A detected difference preserves the approved context, shows the before/after values, and makes only affected coordination actions unavailable. After coordinator approval, `check_connection` returns the revised context to an active owner; call `acknowledge_context` again before reporting or handoff. This coordination state cannot forcibly stop local editing.

After refreshing the task branch from main and running its required verification, use `handoff_pull_request` with the claim ID, pull request number, and concise check results. The pull request must be in the connected repository, target its default branch, use the claimed branch, be authored by the mapped owner, and mention the Linear task identifier or task key. Handoff releases the implementation claim and moves the task to review without marking it complete. The app reads GitHub checks, mapped peer approval, and merge evidence; only confirmed GitHub merge updates completion and Linear.

After a handoff, use `claim_next_task` once to claim the owner's next eligible task. The connector creates the standard `codex/<task-key>` branch reference and `.worktrees/<task-key>` worktree reference. If no eligible work remains, report the returned reason and stop; do not poll or promise an unattended restart.

Codex configuration may be shared across its interfaces, but this must be verified on the team's actual Windows installations. A blocked launch, missing uv executable, locked credential store, or unavailable workspace is a setup failure, not a successful connection.

## Meaning of a report

The service derives ownership from the agent credential, not model-supplied member identifiers. A connector instance uses one work-session identifier for its lifetime. Repeated checks reuse that session. Reports are persisted in PostgreSQL and visible to authenticated teammates; they do not contain the credential.

A report less than five minutes old is labeled Recent report. Older reports and revoked/expired connections are labeled Unknown. Neither label proves the local coding agent is still running. The browser refreshes visible reports every 30 seconds and has a manual refresh control. Closing Codex does not complete a task or change ownership.

Keep summaries short and free of secrets, source code, or full conversations. The connector sends only the requested summary, task identifiers, and branch/worktree references. It does not inspect or upload local files; the agent reads repository instructions and code through its normal local workspace access.

## Reconnect or revoke

Run `login` again to replace the credential; previous connections are revoked. In the web UI, Revoke my agent access rejects future reports from that credential. It does not stop editing on the local computer. Session history is retained; the latest report per member is shown. Revoked access is shown as Unknown.

The coordinator can reassign unfinished work from task details after recording how the old branch/worktree should be handled. The old claim is invalidated before Linear synchronization. A confirmed owner update creates a new context revision for the replacement owner; uncertain provider responses remain visible and use an explicit retry.

If access expires or is revoked, reconnect in the terminal and restart Codex. Network failures return a generic tool error rather than a fabricated status report. The connector does not replay failed activity updates automatically.

## Verification status

Automated service and stdio MCP checks run against PostgreSQL on Linux. Windows Credential Manager, an actual Windows Codex CLI session, and the existing Windows Codex desktop interface remain tracked in issue #11. Linux checks do not establish Windows support.

References: [Codex MCP configuration](https://developers.openai.com/codex/mcp), [FastMCP 3](https://gofastmcp.com/v3/servers/server), and [Python keyring](https://keyring.readthedocs.io/en/latest/).
