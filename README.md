# 15th Floor

**A collaborative Codex workspace for small software teams.**

[![Check workspace](https://github.com/best2135/15th-floor-survivors/actions/workflows/check.yml/badge.svg)](https://github.com/best2135/15th-floor-survivors/actions/workflows/check.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Maturity](https://img.shields.io/badge/status-experimental-orange.svg)](#project-status)

15th Floor connects a team's local Codex environments to one shared web and
Electron workspace. Teammates can discuss work, route prompts, reserve
branches, review agent activity, and move larger changes through a structured
Linear and GitHub workflow without sharing provider credentials or local
filesystems.

![15th Floor shared workspace](docs/assets/workspace.png)

## What it does

- **Prompt sessions** coordinate discussion and lightweight agent work with
  explicit owner approval.
- **Structured delivery** turns approved plans into dependency-aware Linear
  tasks with context revisions and decision tracking.
- **Local Codex environments** remain private. T3 Code owns threads,
  terminals, worktrees, diffs, and Git execution on each member's computer.
- **Branch leases** give one member write authority over a task branch and
  preserve evidence through review and merge.
- **GitHub handoff** records pull-request checks, peer approval, and confirmed
  merge state without merging automatically.
- **One React interface** runs in the browser and in a thin Windows Electron
  shell.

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

The shared service owns coordination state. Each member's local T3 Code
environment owns Codex credentials, source files, terminals, Git operations,
and permission decisions. See [Architecture](docs/architecture.md) for the
full boundary.

## Quick start

Install Python 3.12+, [uv](https://docs.astral.sh/uv/), Node.js 22.12+, and
Docker with Compose.

```sh
git clone https://github.com/best2135/15th-floor-survivors.git
cd 15th-floor-survivors
cp .env.example .env
uv sync --locked
docker compose up -d --wait
```

Generate separate values for `SETUP_KEY` and `PROVIDER_ENCRYPTION_KEY` and add
them to `.env`:

```sh
uv run python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Then migrate and start the API:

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

Open <http://localhost:5173> and create the first workspace with the setup
key. Linear, GitHub, T3 Code, Codex usage reporting, and Electron are optional
for basic local development.

For test databases, platform notes, and every verification command, continue
with the [development guide](docs/development.md).

## Documentation

- [Documentation map](docs/index.md)
- [Contributing](CONTRIBUTING.md)
- [Development setup](docs/development.md)
- [Architecture](docs/architecture.md)
- [Self-hosted evaluation deployment](docs/deployment.md)
- [Codex and T3 Code integration](docs/integrations/codex-t3.md)
- [GitHub integration](docs/integrations/github.md)
- [Linear integration](docs/integrations/linear.md)
- [Windows Electron build and verification](docs/windows-electron.md)
- [Security policy](SECURITY.md)

The approved behavior lives in [the product specification](docs/spec.md),
domain terms live in [CONTEXT.md](CONTEXT.md), and architectural decisions live
under [docs/adr](docs/adr/).

## Project status

15th Floor is an **experimental private-team alpha**. The current release is
designed for one three-person workspace, one GitHub repository, and one Linear
team. It is suitable for local development and evaluation. Production use
still needs a managed identity and recovery path, signed desktop builds,
operational monitoring, backups, and completed multi-computer acceptance
evidence.

The latest `main` state and newest published prerelease are the only supported
versions during alpha.

## Contributing

Small fixes may open a focused pull request directly. Discuss significant
behavior or architecture changes in a GitHub issue first. Contributors do not
need access to the project's Linear workspace or a Codex account.

Read [CONTRIBUTING.md](CONTRIBUTING.md) before changing code. By submitting a
contribution, you agree that it is licensed under the
[Apache License 2.0](LICENSE).

## License

Licensed under the [Apache License 2.0](LICENSE).
