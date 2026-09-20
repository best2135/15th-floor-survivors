# Use local Codex environments and shared collaborative sessions

> Audience: Contributors and maintainers reviewing architectural history.

The product is a collaborative Codex workspace with Prompt sessions and
Structured delivery. Each member's Windows environment owns Codex App Server,
provider credentials, files, Git, terminals, and permission decisions. It
connects outbound to the shared FastAPI service, which owns the team timeline,
prompt requests, approvals, ideas, normalized usage, and coordination records.

This preserves the established one-member/one-machine boundary while allowing
the shared web and Electron interface to feel like one room. Codex App Server is
the primary wrapper integration because it exposes provider threads, streaming
events, permissions, cancellation, and usage. FastMCP remains compatible with
work performed in existing Codex clients.

The central service stores only intentionally shared messages and normalized
events. Provider credentials, absolute paths, unrestricted terminal history,
hidden reasoning, and uncommitted source remain on the owning environment.
Uncommitted diffs are fetched on demand; GitHub owns durable review diffs.

T3 Code supplies the interaction and environment-boundary reference, while the
existing FastAPI/PostgreSQL coordination engine remains authoritative for team
approval, dependencies, context revisions, and evidence. This avoids a rewrite
and keeps Linear limited to approved Structured delivery tasks.
