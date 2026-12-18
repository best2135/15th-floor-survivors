<div align="center">
  <img src="docs/assets/logo.svg" alt="15th Floor logo" width="112" height="112">
  <h1>15th Floor</h1>

  <p>
    <img src="https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white" alt="FastAPI">
    <img src="https://img.shields.io/badge/DB-PostgreSQL%2017-336791?logo=postgresql&logoColor=white" alt="PostgreSQL 17">
    <img src="https://img.shields.io/badge/Web-React%20%2B%20TypeScript-149ECA?logo=react&logoColor=white" alt="React + TypeScript">
    <img src="https://img.shields.io/badge/Desktop-Electron-47848F?logo=electron&logoColor=white" alt="Electron">
    <img src="https://img.shields.io/badge/Status-Experimental%20Alpha-D97706" alt="Experimental Alpha">
    <img src="https://img.shields.io/badge/License-Apache--2.0-2563EB" alt="Apache-2.0">
  </p>

  <p>
    <a href="#run-it-locally">Run locally</a> ·
    <a href="#architecture">Architecture</a> ·
    <a href="#check-a-change">Checks</a> ·
    <a href="#project-status">Status</a> ·
    <a href="#documentation">Docs</a>
  </p>
</div>

15th Floor is a collaborative Codex workspace for small software teams. It connects each member's local Codex and T3
Code environment to one shared web and Electron workspace so teammates can discuss work, route prompts with explicit
owner approval, reserve task branches via branch leases, and move approved plans through Linear and GitHub without
sharing provider credentials or local filesystems.

<p align="center">
  <img src="docs/assets/workspace.png" alt="15th Floor shared workspace" width="860">
  <br>
  <em>Shared coordination workspace: prompt sessions, branch leases, and Linear/GitHub delivery state</em>
</p>

## Architecture

```mermaid
flowchart LR
    Web[Browser or Electron] --> UI[React workspace]
    UI --> API[FastAPI coordination service]
    API --> DB[(PostgreSQL)]
    API --> Linear[Linear]
    API --> GitHub[GitHub]
    UI --> T3[Local T3 Code]
    T3 --> Codex[Member-owned Codex]
```

The shared service owns coordination state: prompt sessions, structured Linear delivery tasks with context revisions,
branch leases, and GitHub check/approval handoff records (never auto-merging). Each member's local T3 Code environment
retains sole ownership of Codex credentials, source files, terminals, worktrees, Git execution, and permission
decisions.

## Run it locally

You need Python 3.12+, [`uv`](https://docs.astral.sh/uv/), Node.js 22.12+, and Docker with Compose.

1. Copy `.env.example` to `.env`, install Python dependencies, and start PostgreSQL:

   ```bash
   cp .env.example .env
   uv sync --locked
   docker compose up -d --wait
   ```

2. Generate separate values for `SETUP_KEY` and `PROVIDER_ENCRYPTION_KEY` and place them in `.env`:

   ```bash
   uv run python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

3. Run database migrations and start the FastAPI coordination service:

   ```bash
   uv run alembic upgrade head
   uv run uvicorn backend.app.main:app --reload
   ```

4. Start the React workspace in a second terminal and open `http://localhost:5173` (Linear, GitHub, T3 Code, Codex usage reporting, and Electron are optional for basic local development):

   ```bash
   cd frontend
   npm ci
   npm run dev
   ```

## Check a change

```bash
# Backend lint, format, type check, and pytest suite
uv run ruff check backend tests migrations
uv run ruff format --check backend tests migrations
uv run ty check backend
uv run pytest

# Frontend typecheck, lint, build, and Playwright tests
cd frontend
npm run typecheck && npm run lint && npm run build
npm test
```

See [docs/development.md](docs/development.md) for test database setup and platform-specific commands.

## Project status

15th Floor is an **experimental private-team alpha** designed for a small team workspace, one GitHub repository, and
one Linear team. It is suitable for local development and evaluation; production deployment still requires managed
identity/recovery, signed desktop builds, monitoring, and backups. Licensed under the [Apache License 2.0](LICENSE).

## Documentation

- [docs/index.md](docs/index.md): full documentation map
- [docs/architecture.md](docs/architecture.md): trust boundaries and system design
- [docs/spec.md](docs/spec.md): approved product specification
- [CONTEXT.md](CONTEXT.md): domain terminology and invariants
- [docs/adr/](docs/adr/): architecture decision records
- [docs/development.md](docs/development.md): local setup, test databases, and verification
- [docs/deployment.md](docs/deployment.md): self-hosted evaluation deployment
- [docs/integrations/codex-t3.md](docs/integrations/codex-t3.md), [docs/integrations/github.md](docs/integrations/github.md), [docs/integrations/linear.md](docs/integrations/linear.md): integration contracts
- [docs/windows-electron.md](docs/windows-electron.md): Windows Electron shell build and verification
- [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md): contribution workflow and security policy
