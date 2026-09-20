# Repository instructions

Applies to this repository and its subdirectories only.

## Before changing code

- Read `docs/spec.md` for the approved scope and acceptance criteria, and `CONTEXT.md` for domain terms.
- Inspect the implementation and all callers of the behavior being changed before choosing a fix. Reuse existing code before adding helpers or dependencies.
- For transition work, read `.agents/skills/transitions-dev/SKILL.md` and use its matching recipe, hooks, and reduced-motion guard. Use transitions-polish when refining existing motion.
- For UI changes, read `docs/linear-references.md` and ADR 0007. Use T3 Code's project/session composition with the project's neutral Linear-inspired typography, density, scrolling, and motion. Preserve keyboard access and reduced motion.
- For architecture changes, read the relevant decision in `docs/adr/` and explain any proposed deviation.

## Implementation

- Style Python according to PEP 8: four-space indentation, 79-character lines, snake_case functions and variables, PascalCase classes, and grouped imports. Use Ruff formatting and linting to keep this consistent.

- Backend: Python, FastAPI, SQLModel/Pydantic, PostgreSQL, and uv. Follow the backend section of the spec for concurrency, validation, and persistence.
- MCP servers: use standalone FastMCP 3 (`from fastmcp import FastMCP`), constrained to major version 3.
- Frontend: React/TypeScript, Tailwind CSS, and shadcn/ui; Electron is a thin Windows wrapper around the same interface.
- Reuse the version-pinned T3 Code local server and embedded Agent workspace for Codex threads, terminals, Git, worktrees, diffs, checkpoints, and pull-request tooling. Do not rebuild those features or vendor T3's private monorepo packages. Keep T3 URLs, credentials, and local paths on the member's device.
- Product shell: projects and sessions on the left, the active Prompt or Structured delivery session in the center, and participants, ideas, context, decisions, and usage on the right. Keep color limited to compact semantic status.
- Local environments own Codex App Server, credentials, files, Git, terminals, and permission decisions. The shared service receives only approved prompts and normalized safe events over authenticated outbound connections.
- Use shadcn/ui primitives whenever the registry provides the needed control or data display. This includes buttons, inputs, dialogs, tables, tabs, badges, avatars, and selects. Style those primitives with project tokens instead of rebuilding substitutes.
- After `shadcn add`, point generated `cn` imports at `@/lib/utils` and use individual `@radix-ui/react-*` packages. Keep the unrelated `cn` and aggregate `radix-ui` packages out of the dependency list.
- Keep the interface comfortably readable: use a 14px base size, reserve 12px for secondary metadata, and keep primary controls and table content at 13px or larger.
- The team overview uses a floating Members/Activity shadcn tab control below the page heading. Members and work sessions are headered shadcn tables with search and filters; work sessions live in Activity.
- Show only joined people in the members table. Manage pending invitations in the invite dialog, and represent roles and statuses with accessible, color-coded shadcn badges.
- Place the secondary `Connect Codex` action immediately before `Invite member` in the overview header.
- Keep `backend/app/main.py` limited to application assembly. Put routes in `api/routes`, shared request dependencies in `api/deps.py`, configuration/database/security in `core`, and SQLModel tables and schemas in `models.py`.
- Keep one backend application. Use direct SQLModel queries and ordinary functions; add a shared abstraction only when actual callers need it.
- Make the smallest complete change for the assigned task. Keep unrelated refactors out of its diff and comments limited to non-obvious reasons or constraints.
- Keep session commands, prompt approvals, task claims, branch leases, context revisions, and ownership checks authoritative on the server. Use append-only ordering, database transactions, and constraints for concurrency correctness.
- T3 performs Git operations locally. Never persist local paths, credentials, or raw Git output in the shared service.
- API and MCP entry points must enforce the same coordination rules. Validate external input and keep credentials out of source, context packages, and logs.
- Use isolated branches/worktrees for implementation tasks. Make changes to shared contracts explicit and coordinate their impact on active work.
- Agents report readiness for review; GitHub provides merge evidence. Preserve the distinction between reported progress, confirmed state, and unknown state.

## Dependencies and verification

- Manage Python dependencies and commands with `uv add`, `uv sync`, and `uv run`; commit `pyproject.toml` and `uv.lock` when the backend is initialized.
- Add Redis, Celery, or Docker only for a concrete requirement described in the change. Durable work must survive process restarts even without a task broker.
- Add a runnable regression check for changed non-trivial behavior. Test database claim races and transaction semantics against PostgreSQL rather than relying on SQLite equivalence.
- Run the relevant configured lint, type, test, and build checks. Use the verified commands below and keep them current when setup changes.
- Validate representative UI interactions visually. Windows installation and Codex integration need Windows verification; Linux checks alone do not satisfy release acceptance.
- After generating a frontend module while Vite is running, reload the live app and check for browser module errors. Restart Vite when its file watcher serves an empty or stale generated module.
- Before handoff, inspect the diff and report the acceptance criteria met, checks run, shared-contract changes, and remaining limitations. Keep specs and implementation consistent.

## Agent skills

### Issue tracker
Development issues and specs live in GitHub Issues.
See `docs/agents/issue-tracker.md`.

### Triage labels
Use the five canonical triage labels.
See `docs/agents/triage-labels.md`.

### Domain docs
Single-context: root `CONTEXT.md` and `docs/adr/`.
See `docs/agents/domain.md`.

## Current development commands

- Setup, database creation, and environment instructions: `README.md`.
- Backend: `uv run uvicorn backend.app.main:app --reload`; migrations: `uv run alembic upgrade head`.
- Backend checks: `uv run ruff check backend tests migrations`, `uv run ruff format --check backend tests migrations`, `uv run ty check backend`, and `uv run pytest`.
- In `frontend`: `npm run dev`, `npm run typecheck`, `npm run lint`, `npm run build`, and `npm test`.
- Tests delete data in their dedicated test databases; never override their URLs with a live database.
