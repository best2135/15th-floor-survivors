# Team workspace

Private collaborative Codex workspace for a three-person team using local
agent environments, shared Prompt sessions, Structured delivery, Linear, and
GitHub.

## Run locally

Install Python 3.12+, uv, Node 22.12+, and Docker Compose. Run commands from the repository root unless noted.

1. Copy `.env.example` to `.env`. Run `uv run python -c "import secrets; print(secrets.token_urlsafe(32))"` twice. Put separate values in `SETUP_KEY` and `PROVIDER_ENCRYPTION_KEY`.
2. Start PostgreSQL: `docker compose up -d --wait`.
3. Install Python dependencies: `uv sync --locked`.
4. Apply migrations: `uv run alembic upgrade head`.
5. Start the API: `uv run uvicorn backend.app.main:app --reload`.
6. In another terminal: `cd frontend`, `npm ci`, then `npm run dev`.
7. Open http://localhost:5173. Create the workspace using your setup key, name, email, and a password of at least 12 characters.

## Windows desktop application

The Electron application is a thin shell around the same hosted React
workspace used in the browser. It does not contain a second backend or a
desktop-only copy of the coordination rules. On first launch, enter the HTTPS
workspace origin supplied by the coordinator, such as
`https://workspace.example.com`.

Build and test it on Windows with Node 22.12 or later:

```powershell
cd desktop
npm ci
npm run typecheck
npm test
npm run test:electron
npm run pack:win
npm run verify:package
npm run test:packaged
```

The assisted per-user installer is written to `desktop/release`. Development
builds are unsigned and may show a Windows reputation warning. A signing
identity is required before distributing a trusted production installer.

For local development, start the browser application and API first, then run:

```powershell
cd desktop
npm start -- --workspace-url=http://127.0.0.1:5173
```

Only loopback HTTP is accepted in development. Packaged builds require HTTPS.
See [the Windows verification guide](docs/windows-electron-verification.md) for
installation, restart, browser parity, Windows Credential Manager, and Codex
CLI/Desktop checks.

The coordinator can invite two teammates. Copy each single-use link and share it privately with its intended recipient. Links expire after 48 hours; revoke an invitation to free its reserved seat. No email is sent automatically. `SETUP_KEY` only initializes an empty database and can be removed after setup. Retain `PROVIDER_ENCRYPTION_KEY` while provider credentials are stored. Ordinary sign-in uses email and password.

Local links point to localhost and are for same-machine development. For teammates on separate computers, deploy the shared web/API service under HTTPS with an accessible URL, configure explicit origins, and set `SECURE_COOKIES=true`. Prefer a same-origin reverse proxy for `/api`; development PostgreSQL credentials are not for deployment. Keep the API and frontend on the same site for strict session cookies. Hosted deployment remains a separate operational slice. This repository now includes Windows Electron packaging, while real hosted-service and multi-client release evidence must still be collected on the team's Windows computers.

## Verification

Create isolated test databases once:

```sh
docker compose exec -T db createdb -U workspace workspace_test
docker compose exec -T db createdb -U workspace workspace_browser_test
```

Use your shell to set `DATABASE_URL` to `postgresql+psycopg://workspace:local-development-only@localhost:54329/workspace_test`, then run `uv run alembic upgrade head`. Restore the normal development URL afterward. In PowerShell, use `$env:DATABASE_URL`; in Bash, prefix the command with `DATABASE_URL=...`.

```sh
uv run ruff check backend tests migrations
uv run ruff format --check backend tests migrations
uv run ty check backend
uv run pytest
```

In `frontend`:

```sh
npm run typecheck
npm run lint
npm run build
npm run test:unit
npx playwright install chromium
npm test
```

The API tests reset data only in a database whose name ends in `_test`. Browser checks start their own servers and recreate the dedicated `_browser_test` schema. Never point these at a live database. Override `TEST_DATABASE_URL` and `BROWSER_DATABASE_URL` for other PostgreSQL hosts. Apply migrations to the API test database first; browser checks apply them automatically.

Tests exercise the public API with PostgreSQL and the browser with the real API. CI repeats these checks. Browser screenshots and failure traces are written to the ignored test-results directory. Windows execution and packaging are not validated by Linux browser checks.

## Authentication and scope

Passwords use Argon2 through pwdlib. Opaque sessions are stored hashed in PostgreSQL, expire after seven days, and are revoked on sign-out. Invitations store only a token hash and bind the account to the coordinator's nominated email. Possession of the invitation is the admission credential; this release has no email delivery or email-verification provider. Mutation requests require a same-origin/allowlisted request plus the custom browser header. Sign-in is limited to ten attempts per email in fifteen minutes using PostgreSQL, without Redis.

Self-service password recovery and a managed identity provider are not implemented. Workspace operators must arrange recovery before production use; do not expose a password-reset endpoint without a verified recovery channel. Expired auth records can be removed operationally; automated retention is deferred for this three-person slice.

Read [AGENTS.md](AGENTS.md) for repository rules, [the spec](docs/spec.md) for scope, and [the auth decision](docs/adr/0004-private-workspace-authentication.md) for trade-offs.

## Collaborative sessions

Use **New session** to choose Prompt session or Structured delivery, execution
intent, and participants. Prompt sessions provide the shared timeline, explicit
owner-targeted Codex requests, and internal ideas. Ideas remain inside the
workspace and never publish directly to Linear.

Open **Agent workspace** to use the member's local T3 Code environment inside
the team application. Start the pinned runtime on that computer, complete T3's
local pairing flow, and enter its base URL in the Agent workspace header:

```sh
npx t3@0.0.40 --port 41235
```

The environment URL is stored in that browser only. T3 owns the private Codex
threads, terminal, Git, worktrees, checkpoints, diffs, and pull-request tools;
the FastAPI service cannot read the embedded origin.

Workspace-write requests reserve a branch before they run. Choose an existing
unclaimed branch or accept the suggested `codex/<work-id>-<slug>` name, then
open Agent workspace to create and confirm its isolated T3 worktree. Default,
stale, dirty, conflicting, and another member's leased branches remain blocked.
Push and PR actions execute locally through T3; the shared service stores only
normalized branch and commit evidence.

From a shared Session, choose **Open agent workspace**. To list and link that
Session to one of the member's existing T3 threads, issue a local scoped token
and paste it into the bridge field:

```sh
npx t3@0.0.40 auth session issue --ttl 8h --label "15th Floor" --token-only
```

The token is held in browser session storage and the Session-to-thread mapping
is local to that device. Neither is sent to FastAPI. Once the environment owner
approves a shared prompt, **Run in T3** reserves one durable attempt, dispatches
it to the linked thread with T3's approval-required runtime mode, and reflects
running, completed, interrupted, or failed status in the shared Session. Keep
Agent workspace open while the run completes so it can project the terminal
state. **Cancel run** opens the linked Agent workspace, interrupts only the T3
turn recorded for that durable attempt, and reconciles the result.
When T3 pauses for a command or file approval, the shared prompt shows **Needs
input** and links the owner back to T3's provider-specific approval controls.
Resolving it there returns the shared prompt to **Running**.

From a Session's People panel, choose **Share Codex usage**. On the owning
computer, pair the small usage reporter:

```sh
uv run python -m backend.usage_reporter pair --server https://workspace.example.com --label "My Windows PC"
```

Enter the single-use code when prompted. The credential is stored in the OS
credential store. Send one normalized presence and usage snapshot with:

```sh
uv run python -m backend.usage_reporter heartbeat --server https://workspace.example.com
```

Use `--private-usage` to report presence while showing usage as Private. The
heartbeat sends remaining percentages and reset times only; Codex account IDs,
plan type, credits, and authentication remain local. Keep presence and usage
fresh every five minutes with:

```sh
uv run python -m backend.usage_reporter watch --server https://workspace.example.com
```

The reporter never receives prompts or touches the repository. T3 owns all
local agent execution.

## Codex work sessions

Follow [the connection guide](docs/codex-connection.md) to connect an existing client. Credentials stay in the OS credential store; only identity and reported activity appear in the website. Actual Windows verification remains tracked in ticket #11.

Reconnecting replaces the member's agent credential and lets `check_connection`
resume one durable active claim with its current context and decisions. Coordinator
reassignment immediately invalidates the old claim, records unfinished-work
handling, retries uncertain Linear ownership updates, and creates a new context
revision only after Linear confirms the replacement owner.

## Linear plan review

The coordinator opens Plan review and supplies a restricted Linear personal
API key, selects one team, and maps each workspace member. The key is encrypted
with `PROVIDER_ENCRYPTION_KEY` and is never returned to the browser. Use a key
limited to the selected team with the read/write access needed to create issues.

The coordinator's Codex can submit a draft with the `submit_plan` MCP tool. A
human coordinator edits and approves that draft in the app. Approved tasks are
published through durable sync operations. An uncertain provider response is
reconciled by the task's private marker before another create is attempted.
Dependency edges publish as Linear blocking relations before a batch becomes
claimable. A prerequisite needs confirmed GitHub merge evidence unless the
coordinator authorizes an early start against a contract shared by both tasks.

Task details can check the synchronized Linear issue for requirement, owner,
or dependency changes. Substantive differences create a pending context
revision for the changed task and affected dependents; whitespace-only changes
and comments do not. Coordinator approval preserves the comparison, updates
active claims to the new revision, and requires agents to acknowledge again.

This private MVP uses one coordinator-owned personal API key. OAuth is required
before distributing the app to unrelated workspaces. Real Linear verification
still requires a coordinator-provided key and selected team.

## GitHub review handoff

In Plan review, the coordinator connects the project as `owner/repository` with
a fine-grained token restricted to that repository and maps every joined member
to a collaborator. The token needs metadata, pull request, Actions, and commit
status read access. Branch-protection read access is used when the repository
plan exposes it; unavailable policy data is recorded as unknown and prevents a
merge from being labeled compliant. The token is encrypted with the same
provider secret and never returned to the browser or MCP tools.

An owner uses `handoff_pull_request` after refreshing from main and recording
verification results. GitHub Actions jobs and commit statuses provide check
evidence; third-party Checks API results require a GitHub App. GitHub remains
authoritative for checks, peer approval,
and merge state. The app never merges automatically; it records policy violations
factually and retries Linear completion when provider confirmation is uncertain.
After a handoff, `claim_next_task` claims the owner's next eligible task once.
When none is ready, it reports that result and tells the session to stop.

## Project layout

The backend follows the useful boundaries of the FastAPI full-stack template:

```text
backend/
  app/
    main.py              # App assembly and middleware
    models.py            # SQLModel tables and public schemas
    task_details.py      # Task context and detail read projection
    review_handoffs.py   # Review, merge, and completion transitions
    plan_sync.py         # Durable Linear plan synchronization
    reassessments.py     # Context comparisons and revision approval
    api/
      main.py            # Router assembly
      deps.py            # Database and authentication dependencies
      routes/
        login.py
        workspace.py
        invitations.py
        agents.py
        plans.py
        reports.py
        reviews.py
        github.py
    integrations/
      linear.py          # Linear GraphQL boundary
      github.py          # GitHub REST boundary
    core/
      config.py
      db.py
      security.py
  connector.py           # Local FastMCP 3 connector
frontend/
  src/App.tsx            # Session and navigation seam
  src/components/
    WorkspaceAccess.tsx  # Setup, sign-in, and invitation access
    TeamOverview.tsx     # Members, activity, and invitations
  src/components/ui/     # Installed shadcn component source
  src/lib/contracts.ts   # Shared coordination response types
migrations/
tests/
  scenarios.py           # Reusable public workflow setup
```

Python dependencies remain in the root uv project. Routes are HTTP adapters;
focused coordination modules own task-detail reads and durable state
transitions. There is no generic repository or service framework. This borrows
structure from the
[FastAPI full-stack template](https://github.com/fastapi/full-stack-fastapi-template),
not its unrelated integrations or deployment stack.

### shadcn/ui

The app installs shadcn components as source under `frontend/src/components/ui`.
`components.json` configures the shadcn CLI; Radix and the styling utilities are
runtime dependencies. A package named `shadcn` is not needed at runtime.

Add components individually when a screen needs them, and preserve existing
styling rather than overwriting it. Use the installed transitions.dev skill for
future motion work.
