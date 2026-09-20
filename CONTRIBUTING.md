# Contributing to 15th Floor

> Audience: Human contributors and maintainers.

Thank you for helping improve 15th Floor. This project is an experimental
private-team alpha, so focused changes with explicit verification are easier to
review and safer to merge.

By submitting a contribution, you agree that it is licensed under the
[Apache License 2.0](LICENSE). Participation is governed by the
[Code of Conduct](CODE_OF_CONDUCT.md).

## Choose the right starting point

Small fixes and documentation corrections may open a pull request directly.
Open a GitHub issue before significant behavior, architecture, dependency, or
workflow changes so scope can be agreed first. Security reports follow
[SECURITY.md](SECURITY.md), not public issues.

GitHub is the complete public contribution surface. You do not need access to
the project's Linear workspace, a Codex account, or a connected T3 Code
environment.

## Set up the project

Follow [docs/development.md](docs/development.md). Basic backend and web work
requires PostgreSQL and generated local secrets. Provider integrations are
optional unless the change touches them.

Create a descriptive branch from current `main`. No human branch naming scheme
is enforced; the `codex/` prefix is reserved for coding-agent branches. Keep
one pull request focused on one behavior or closely related set of changes.

## Work within the architecture

Read [docs/architecture.md](docs/architecture.md), [docs/spec.md](docs/spec.md),
and [CONTEXT.md](CONTEXT.md) before changing shared behavior. Read the relevant
record under [docs/adr](docs/adr/) before changing an established architectural
boundary. Propose a new ADR when a change reverses or materially extends one.

Key rules:

- FastAPI and PostgreSQL are authoritative for shared coordination and
  concurrency.
- T3 Code owns local Codex execution, files, terminals, worktrees, diffs, and
  Git operations.
- GitHub owns pull-request review, checks, and merge evidence.
- Linear receives approved Structured delivery tasks only.
- Credentials, local paths, unrestricted output, and hidden reasoning remain
  outside shared storage.

Coding agents must also follow [AGENTS.md](AGENTS.md).

## Coding standards

### Python

Use Python 3.12+, FastAPI, SQLModel/Pydantic, PostgreSQL, and uv. Follow PEP 8,
Ruff's 79-character limit, type annotations, and the existing direct-function
style. Keep `backend/app/main.py` limited to application assembly. MCP servers
use standalone FastMCP 3.

A SQLModel table change requires an Alembic migration and PostgreSQL-backed
regression coverage. Describe data migration or compatibility effects in the
pull request.

### React and Electron

Use TypeScript, React, Tailwind CSS, and existing shadcn/ui primitives. Reuse
project tokens and installed components before adding dependencies. Preserve
the neutral, dark-first Linear-inspired density, a 14px readable base size,
keyboard access, visible focus, and reduced-motion behavior. Read
[docs/linear-references.md](docs/linear-references.md) for visual work.

Include before-and-after screenshots for visible changes. Electron release
changes require real Windows verification using
[docs/windows-electron.md](docs/windows-electron.md).

## Verify the change

Run checks relevant to the changed area. GitHub CI runs the complete Linux and
Windows matrix.

Backend:

```sh
uv run ruff check backend tests migrations
uv run ruff format --check backend tests migrations
uv run ty check backend
uv run pytest
```

Frontend:

```sh
cd frontend
npm run typecheck
npm run lint
npm run build
npm run test:unit
npm test
```

Desktop:

```sh
cd desktop
npm run lint
npm run typecheck
npm test
```

Run `npm run test:electron`, `npm run pack:win`, `npm run verify:package`, and
`npm run test:packaged` on Windows when desktop packaging or privileged shell
behavior changes.

Tests delete data only from databases whose names end in `_test`. Follow the
dedicated database setup in [docs/development.md](docs/development.md); never
point tests at development, staging, or production data.

## Keep documentation current

Update affected documentation in the same pull request as a behavior change:

- user behavior in `README.md` or the relevant integration guide;
- contributor commands in this guide or `docs/development.md`;
- current system boundaries in `docs/architecture.md`;
- approved product behavior in `docs/spec.md`;
- architectural reasons in a new or amended ADR;
- canonical terminology in `CONTEXT.md`.

Link to a source of truth instead of copying it into another page.

## Open the pull request

Target `main` with a clear imperative title. Complete the pull-request template
with the behavior change, verification evidence, documentation impact, and any
shared-contract or migration changes. Keep generated output, credentials,
private URLs, personal data, and machine-specific paths out of commits and
screenshots.

A pull request merges after required CI passes and at least one maintainer or
peer approves it. Approval does not authorize unrelated scope or automatic
merging.
