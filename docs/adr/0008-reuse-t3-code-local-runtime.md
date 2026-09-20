# Reuse T3 Code for the local agent workspace

> Audience: Contributors and maintainers reviewing architectural history.

Use the published, version-pinned T3 Code server and its complete local web
interface for Codex execution, provider threads, terminals, Git, worktrees,
diffs, checkpoints, and pull-request tooling. Embed that interface as a local
Agent workspace inside this product instead of rebuilding those capabilities.

The FastAPI/PostgreSQL application remains authoritative for the private team:
shared sessions, owner approvals, internal ideas, usage policy, Structured
delivery, Linear synchronization, and GitHub merge evidence stay here. Each
member configures a loopback or authenticated T3 environment URL locally. The
URL, T3 credentials, provider credentials, paths, and unrestricted local output
never enter the shared service.

T3 Code's private client-runtime packages are not published independently, and
copying its full monorepo would replace the team's Python backend and shadcn
interface with another product's event engine, authentication, component
system, and release process. Keep T3 behind its running server boundary and
adapt only intentionally shared events. A small Python process reports
normalized Codex limits until T3 exposes that data through its HTTP boundary;
it cannot receive prompts or access the repository.
