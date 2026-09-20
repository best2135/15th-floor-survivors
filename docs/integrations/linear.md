# Linear integration

> Audience: Workspace coordinators configuring Structured delivery.

Linear owns approved plans, task records, assigned human owners, dependency
relations, and visible task status. Prompt-session chat and ideas remain inside
15th Floor and never publish directly to Linear.

## Create the connection

Create a personal Linear API key with the narrowest access available for the
selected team. The key must be able to read teams, members, issues, owners, and
dependencies and to create or update the approved tasks managed by this
workspace.

As the workspace coordinator:

1. Open **Plan review** and connect Linear.
2. Enter the API key and inspect available teams.
3. Select one team.
4. Map every joined workspace member to the corresponding Linear member.
5. Save the connection.

The backend encrypts the key with `PROVIDER_ENCRYPTION_KEY`. It never returns
the key to the browser, MCP tools, models, or logs. Provider writes appear as
the key owner and share that account's rate limits.

## Publish Structured delivery

The coordinator's Codex may submit a dependency-aware draft through the MCP
`submit_plan` tool. A human coordinator edits and approves the draft in the
application. Approval creates durable synchronization intent before Linear
calls begin. Tasks and blocking relations become claimable only after Linear
confirms them.

Uncertain provider responses remain visible and are reconciled by private
operation markers before retrying. Direct Linear changes to requirements,
owner, or dependencies create a reviewable context revision for affected work.
Agents acknowledge the revised context before further reporting or handoff.

Task completion follows confirmed GitHub merge evidence. If updating Linear is
uncertain afterward, the durable operation can be retried without inventing a
successful result.

This personal-key flow is for the private alpha. Use Linear OAuth before
serving unrelated workspaces or when each member needs individual attribution.
