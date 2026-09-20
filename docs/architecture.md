# Architecture

> Audience: Contributors and maintainers changing system behavior.

15th Floor coordinates a small team's local Codex environments. The shared
application owns team intent and evidence; it does not become a remote shell
for members' computers.

## System map

```mermaid
flowchart TB
    subgraph Device[Member device]
        Browser[Browser or Electron]
        React[React workspace]
        T3[T3 Code 0.0.40]
        Codex[Codex]
        Checkout[Private checkout and worktrees]
        Browser --> React
        React --> T3
        T3 --> Codex
        T3 --> Checkout
    end

    subgraph Shared[Shared deployment]
        API[FastAPI]
        MCP[FastMCP connector]
        DB[(PostgreSQL)]
        API --> DB
        MCP --> API
    end

    React -->|authenticated HTTPS| API
    API --> Linear[Linear GraphQL API]
    API --> GitHub[GitHub REST API]
```

## Ownership boundaries

| Concern                                                              | Authority                        |
| -------------------------------------------------------------------- | -------------------------------- |
| Shared sessions, prompts, approvals, ideas, decisions, branch leases | FastAPI and PostgreSQL           |
| Passwords and browser sessions                                       | FastAPI and PostgreSQL           |
| Codex threads, permissions, terminal, files, diffs, checkpoints      | Member-owned T3 Code environment |
| Local Git commands, worktrees, pushes, pull-request creation         | T3 Code                          |
| Plans, task records, assigned human owners                           | Linear after Structured approval |
| Pull-request review, checks, and merge evidence                      | GitHub                           |
| Provider credentials and absolute local paths                        | Member device                    |

The browser communicates directly with its local T3 server. T3 URLs, bridge
tokens, worktree paths, provider credentials, unrestricted terminal output,
and hidden reasoning never enter shared storage. The shared API accepts only
bounded normalized evidence such as repository, branch, commit, changed-file
metadata, status, and safe event summaries.

## Application components

### Backend

`backend/app/main.py` assembles one FastAPI application. Routes under
`backend/app/api/routes/` authenticate requests and call focused coordination
functions. `backend/app/models.py` defines SQLModel tables and public schemas.
PostgreSQL constraints and transactions enforce ownership, sequencing, task
claims, and branch exclusivity. Alembic owns schema history.

Provider adapters under `backend/app/integrations/` validate responses at the
Linear and GitHub boundaries. Provider tokens are encrypted with
`PROVIDER_ENCRYPTION_KEY` and are never returned to clients.

`backend/connector.py` exposes the same coordination rules through standalone
FastMCP 3 for work performed in regular Codex clients. It does not run agents
or inspect source files.

### Frontend

`frontend/` is a React and TypeScript application built with Vite, Tailwind
CSS, and shadcn/ui source components. It provides the same shared interface to
web browsers and Electron. The authenticated API is available under `/api`.
During local development Vite proxies that path to FastAPI.

The Agent workspace embeds a member-configured local T3 environment and keeps
its URL and token in device-local browser state. A narrow adapter calls only
the pinned T3 RPC methods needed for branch listing, worktree creation, status,
push, and pull-request actions.

### Desktop

`desktop/` is a hardened Electron shell around the hosted React workspace. It
stores only the validated workspace origin, restricts navigation, and exposes a
small first-run setup bridge. It does not contain another backend or duplicate
coordination rules.

### Database

PostgreSQL stores workspace membership, sessions, plans, decisions, task
claims, context revisions, branch leases, durable provider operations, and
normalized evidence. Durable intent is committed before external I/O, and
provider results are recorded afterward so uncertain responses can be
reconciled safely.

Redis and Celery are intentionally absent because current durable work does not
require a broker.

## Workflow boundaries

### Prompt session

A Prompt session supports shared discussion and lightweight work. Another
member's agent runs only after its environment owner approves the request. The
first approved write reserves a branch lease and requires a fresh isolated T3
worktree before execution. Larger or cross-owner work can be promoted into a
Structured delivery plan without publishing room ideas directly to Linear.

### Structured delivery

The coordinator approves a bounded plan. The service synchronizes tasks and
dependencies to Linear, owners claim eligible tasks, and agents acknowledge a
versioned context package. Scope or contract changes produce reviewable context
revisions. GitHub review and confirmed merge provide completion evidence.

### Branch lifecycle

The shared service owns `reserved`, `active`, `review`, `merged`, recovery, and
abandonment states. T3 performs the actual Git operations. PostgreSQL prevents
two open leases for the same repository branch. Stale, dirty, mismatched, or
active-run state blocks moves and writes. Reassignment transfers the existing
lease and invalidates evidence from the former owner.

## Security model

The private alpha uses Argon2 passwords, hashed opaque sessions, HttpOnly
SameSite cookies, origin checks, encrypted provider credentials, single-use
invitations, and persisted login throttling. The workspace operator can access
shared content; the product is not end-to-end encrypted.

Production use needs TLS, backups, managed identity and recovery, monitoring,
secret rotation, signed desktop builds, and completed multi-computer evidence.
See [Deployment](deployment.md) and [Security](../SECURITY.md).

## Architectural decisions

The records under [docs/adr](adr/) explain the current boundaries. Update or
supersede the relevant ADR when a change alters an authority boundary,
integration strategy, authentication model, or persistence guarantee.
