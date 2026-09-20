# Development

> Audience: Contributors running or verifying the project locally.

## Prerequisites

- Python 3.12 or newer
- [uv](https://docs.astral.sh/uv/)
- Node.js 22.12 or newer with npm
- Docker with Compose, or another PostgreSQL 17-compatible server
- Windows for Electron packaging and release evidence

Backend and web development are supported on Linux and Windows. macOS is best
effort. Linear, GitHub, T3 Code, Codex, and Electron are optional unless the
change touches those features.

## Install and configure

From the repository root:

```sh
cp .env.example .env
uv sync --locked
docker compose up -d --wait
```

Generate two different secrets:

```sh
uv run python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Put one in `SETUP_KEY` and the other in `PROVIDER_ENCRYPTION_KEY` inside `.env`.

| Variable                  | Required                       | Development value                      | Rotation effect                                                        |
| ------------------------- | ------------------------------ | -------------------------------------- | ---------------------------------------------------------------------- |
| `DATABASE_URL`            | Yes                            | Compose URL from `.env.example`        | Pointing elsewhere changes all stored state                            |
| `SETUP_KEY`               | For an empty database          | Random value of at least 32 characters | Safe to remove after first workspace setup                             |
| `PROVIDER_ENCRYPTION_KEY` | Before storing provider tokens | Separate random value                  | Existing Linear and GitHub tokens become unreadable if lost or changed |
| `SECURE_COOKIES`          | Yes                            | `false` for loopback HTTP only         | Set `true` for HTTPS deployments                                       |
| `ALLOWED_ORIGINS`         | Yes                            | JSON list containing the Vite origin   | Requests from omitted browser origins are rejected                     |

Apply migrations and start the API:

```sh
uv run alembic upgrade head
uv run uvicorn backend.app.main:app --reload
```

In another terminal:

```sh
cd frontend
npm ci
npm run dev
```

Open <http://localhost:5173>. The first user creates the workspace with the
setup key, a name, an email address, and a password of at least 12 characters.

FastAPI's generated OpenAPI interface is available at
<http://127.0.0.1:8000/docs> while the API is running.

## Test databases

Create isolated databases once:

```sh
docker compose exec -T db createdb -U workspace workspace_test
docker compose exec -T db createdb -U workspace workspace_browser_test
```

Apply migrations to the API test database:

```sh
DATABASE_URL=postgresql+psycopg://workspace:local-development-only@localhost:54329/workspace_test uv run alembic upgrade head
```

PowerShell equivalent:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://workspace:local-development-only@localhost:54329/workspace_test"
uv run alembic upgrade head
Remove-Item Env:DATABASE_URL
```

Tests refuse destructive cleanup unless the database name ends in `_test`.
`tests/conftest.py` uses `TEST_DATABASE_URL` when provided. Browser checks use
`BROWSER_DATABASE_URL` and apply migrations to their dedicated database. Never
point either variable at development, staging, or production data.

## Verification commands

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
npx playwright install chromium
npm test
```

Desktop unit checks run on Linux or Windows:

```sh
cd desktop
npm ci
npm run lint
npm run typecheck
npm test
```

Windows Electron and package checks:

```powershell
cd desktop
npm run test:electron
npm run pack:win
npm run verify:package
npm run test:packaged
```

Use [the Windows checklist](windows-electron.md) for release evidence. Linux
browser checks do not satisfy Windows acceptance.

## Database changes

Change SQLModel tables and public schemas together, generate an Alembic
revision, inspect the migration, and exercise it against PostgreSQL. Include a
regression check for transaction or constraint behavior. A schema change is
incomplete without its migration.

Useful commands:

```sh
uv run alembic revision --autogenerate -m "describe the change"
uv run alembic upgrade head
uv run alembic check
```

## Optional integrations

- [Codex and T3 Code](integrations/codex-t3.md)
- [GitHub](integrations/github.md)
- [Linear](integrations/linear.md)
- [Windows Electron](windows-electron.md)

Provider credentials belong in the application connection flow, not `.env`,
test fixtures, source files, screenshots, or shell history.

## Repository layout

```text
backend/       FastAPI application, FastMCP connector, and local reporter
frontend/      React web interface and browser tests
desktop/       Windows Electron shell and package tests
migrations/    Alembic schema history
tests/         PostgreSQL-backed backend and connector tests
docs/          Product, contributor, operator, and architecture documentation
```
