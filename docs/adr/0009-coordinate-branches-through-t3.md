# Coordinate branches through T3 and server leases

> Audience: Contributors and maintainers reviewing architectural history.

Use T3 Code's version-pinned VCS RPC for local branch listing, worktree
creation, status, push, and pull-request operations. Do not run Git from the
FastAPI service and do not copy T3's Git implementation or unpublished client
packages.

FastAPI and PostgreSQL own normalized branch intent, exclusive leases,
authorization, lifecycle, and audit events. The browser sends only repository,
branch, commit, count, freshness, and status evidence. T3 URLs, credentials,
filesystem paths, and raw command output remain on the member's device.

This extends ADR 0008 without changing its boundary: T3 remains the local
runtime while the shared application coordinates team policy. The adapter is
limited to named T3 0.0.40 VCS methods, validates every response, and exposes
no arbitrary Git command or destructive operation.
