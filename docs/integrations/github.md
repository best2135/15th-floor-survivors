# GitHub integration

> Audience: Workspace coordinators configuring review and merge evidence.

GitHub owns pull requests, reviews, checks, and merge state. 15th Floor reads
that evidence and coordinates branch leases; it does not merge pull requests
automatically. T3 Code performs local pushes and pull-request creation.

## Create a fine-grained token

Create a fine-grained personal access token restricted to the one repository
used by the workspace. Grant only the access needed by the current integration:

- Metadata: read
- Administration: read, for collaborators and branch-protection policy
- Actions: read
- Commit statuses: read
- Pull requests: read
- Contents: read and write, for branch discovery and post-merge remote branch
  deletion

GitHub plan and repository policy can make branch-protection details
unavailable. 15th Floor records that policy as unknown instead of claiming the
pull request is compliant. Third-party Checks API results require a GitHub App
and are outside the personal-token integration.

Treat the token as a secret. Do not paste it into issues, chat, source files,
`.env`, command output, or screenshots.

## Connect the repository

As the workspace coordinator:

1. Open project settings and choose the GitHub connection.
2. Enter `owner/repository` and the fine-grained token.
3. Inspect the repository.
4. Map every joined workspace member to a repository collaborator.
5. Save the connection.

The backend encrypts the token with `PROVIDER_ENCRYPTION_KEY` and never returns
it to the browser or MCP tools.

## Review evidence

A task owner prepares an isolated branch through T3, pushes it, opens a pull
request, runs the required checks, and calls `handoff_pull_request`. The pull
request must use the connected repository and default base branch, match the
leased head branch and commit, be authored by the mapped owner, and identify
the related Linear task.

15th Floor reads GitHub Actions jobs, commit statuses, mapped peer reviews, and
merge state. Confirmed merge closes the lease, updates completion, and requests
remote branch deletion. A deletion failure remains recoverable and does not
change GitHub's merge truth. Local worktree cleanup is always an explicit owner
action in T3.

Replace the personal token with a GitHub App before serving unrelated
workspaces or when webhook delivery, per-user attribution, or third-party
Checks API coverage becomes required.
