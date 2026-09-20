# Native version-control coordination

## Status

Approved in conversation on 2026-09-20. This document records the agreed
design before implementation.

## Problem

Each teammate owns a different computer, Codex account, checkout, and T3 Code
environment. The shared application can route work and verify GitHub merges,
but it cannot yet coordinate which branch an owner should use. A branch typed
into an agent claim or selected privately in T3 can collide with another
member's work, drift from the approved base, or become detached from the task
and review evidence.

The application needs native branch selection and shared branch ownership. It
does not need another full Git client.

## Product boundary

T3 Code remains the local Git runtime. It owns repositories, worktrees,
checkouts, fetches, commits, pushes, diffs, terminals, credentials, and local
recovery. The React client uses T3's version-pinned VCS surface for local Git
operations and sends only normalized evidence to FastAPI. Local paths, Git
credentials, raw terminal output, and unrestricted command results never enter
the shared service.

FastAPI and PostgreSQL own branch intent, leases, permissions, lifecycle,
audit events, and concurrency. GitHub owns published branch and pull-request
evidence. This design keeps the boundary from ADR 0008: the application adapts
T3's running server instead of copying T3 packages or implementing Git in
Python.

Version one supports one repository. It exposes branch selection and creation,
fetch and refresh, comparison state, publish/push, and pull-request creation.
Rebase, reset, stash, cherry-pick, force-push, conflict editing, arbitrary Git
commands, and multi-repository sessions remain in T3 or deferred.

## Ownership model

A branch lease belongs to one deliverable:

- a Structured plan task; or
- the first approved workspace-write prompt request in a Prompt session.

Read-only requests do not acquire a branch. Promotion from Prompt to Structured
delivery carries the selected branch and provenance rather than creating an
unrelated branch.

Exactly one member and local environment may hold the write lease for a
repository branch. All project members may inspect shared branch evidence,
session participants may review it, the lease owner may execute local Git
actions, and the coordinator may approve a move, reassignment, or abandonment.
The coordinator assigns branch intent; the environment owner confirms the
actual checkout on their computer.

The repository default branch is read-only for agent work. The application
suggests `codex/<task-id>-<short-slug>` from the approved base. The owner may
confirm it or choose an existing unclaimed branch. Branch names preserve their
real spelling, but active lease uniqueness is case-insensitive because the
team works on Windows.

## Data model

Add one `BranchLease` SQLModel table. It contains:

- workspace, repository identity, display branch, and normalized branch;
- exactly one nullable deliverable reference: `plan_item_id` or
  `prompt_request_id`;
- owner member and confirmed local environment;
- base branch and base commit;
- last confirmed head commit;
- ahead and behind counts;
- lifecycle status;
- optional pending branch, owner request, and coordinator approval for an
  audited move;
- freshness timestamp and last recoverable error;
- created, confirmed, updated, and closed timestamps.

The lifecycle is:

`reserved → active → review → merged`

`needs_attention`, `reassigned`, and `abandoned` are explicit exits or recovery
states. `reserved`, `active`, `needs_attention`, `reassigned`, and `review` are
open states; `merged` and `abandoned` are closed. A partial unique PostgreSQL
index on workspace, repository, and lower-cased branch prevents more than one
open lease. A second partial unique index reserves a pending move target before
the owner changes their local checkout. A check constraint requires exactly
one deliverable reference.
Existing `TaskClaim.branch`, `TaskClaim.worktree`, and review-handoff fields
remain as legacy historical evidence while the lease becomes authoritative for
current ownership. New APIs never accept or persist a local worktree path.

Branch changes append ordinary shared session events. Events record claims,
confirmed checkouts, pushes, divergence, moves, reassignments, pull-request
creation, review readiness, merge, abandonment, and recoverable failures. They
never contain local paths or credentials.

## Server operations

The API provides direct operations rather than a generic Git-command endpoint:

- list shared leases visible to the current member;
- reserve a suggested or existing branch for a deliverable;
- confirm local checkout with environment, base commit, and head commit;
- refresh normalized branch evidence;
- record push or recoverable failure evidence;
- move a clean inactive lease to another branch with owner and coordinator
  confirmation;
- transfer a lease during an authorized task reassignment;
- attach a matching GitHub pull request and enter review;
- close a lease after confirmed merge or explicit abandonment.

Reservation and confirmation use idempotency keys. Mutations lock the
deliverable and normalized branch in one database transaction. Database
constraints decide races even when two browsers submit simultaneously. A
cached or disconnected client cannot acquire, move, publish, or close a lease.

The existing claim endpoint stops accepting arbitrary branch/worktree strings.
For Structured delivery it creates or reuses the task's suggested reserved
lease in the claim transaction. The legacy claim fields receive
server-generated logical evidence rather than a client-supplied filesystem path. For Prompt
delivery the owner approves the request first, then reserves and confirms a
lease before a T3 write attempt can start. Existing sessions and claims are not
backfilled speculatively; they acquire a lease only before their next write.

When a Prompt deliverable is promoted, the server retargets the same lease from
its prompt request to the selected Structured plan task in one transaction
and appends a provenance event. The lease never has two deliverable references
at once, and no second writer is created during promotion. If the approved
plan contains multiple tasks, the coordinator selects the one continuation
task during plan approval; every other task receives its own lease when
claimed.

## Local T3 flow

The React client connects to the already-authenticated, version-pinned T3
environment. A small typed adapter calls the running server's existing VCS RPC
methods; it does not import unpublished T3 client packages or copy T3's Git
implementation. The adapter exposes only the capabilities needed by this
feature:

- list local and matching remote refs;
- refresh local and remote status;
- create an isolated worktree from an approved base or existing branch;
- confirm current branch, clean/dirty state, base/head commits, and
  ahead/behind counts;
- publish/push and create or open the matching pull request;
- remove a completed local worktree only after explicit owner action.

The adapter validates every T3 response. It accepts only the repository already
matched to the workspace's GitHub connection. The FastAPI service never calls
T3 and never receives a local filesystem path. The browser holds the T3 URL and
token in device-local storage as it does today.

Opening the picker refreshes refs. Claim, move, push, and pull-request actions
refresh again immediately before mutation. Other screens display cached state
with a freshness timestamp. The application does not continuously poll or
automatically pull/rebase branches.

## User experience

The session or task header shows a compact branch control beside repository and
run state. The write-approval flow requires a branch before starting. A
searchable shadcn picker displays:

- branch name and local or remote source;
- current/default/protected status;
- active lease owner and task;
- base and abbreviated head commit;
- ahead/behind state and freshness;
- disabled reasons for protected, leased, stale, or invalid choices;
- a `Create branch` action using the suggested name.

Detailed Git controls remain in Agent workspace. Meaningful branch events
appear in the shared timeline. The interface uses existing project tokens,
keyboard navigation, focus treatment, readable type scale, reduced motion, and
compact semantic badges.

## State transitions and failures

- A reservation does not authorize writes. The owner must successfully create
  or select the T3 worktree and confirm the expected head before activation.
- Disconnecting or ending an agent run retains the lease.
- An active run or dirty worktree blocks branch moves. Moving work requires an
  explicit audited action, no active run, a clean worktree, owner confirmation,
  and coordinator approval.
- Reassignment transfers the lease. The new owner fetches it into an isolated
  worktree and confirms the recorded head. The former owner immediately loses
  server-side write authority.
- Base advancement is displayed as behind or diverged. No automatic rebase or
  pull occurs. The owner resolves it in T3; shared-contract changes trigger the
  existing context-reassessment flow.
- Push rejection, merge conflict, or provider failure retains the lease and
  checkpoint, marks the operation recoverable, and sends the owner to T3.
- A deleted or force-pushed leased branch freezes new writes as
  `needs_attention`. The app never silently recreates or rewrites it.
- Offline or stale T3/GitHub data remains visible as read-only. Authoritative
  state must return before any branch mutation.
- A lease enters `review` only when a real GitHub pull request has the expected
  repository, head branch, and head commit.
- Confirmed GitHub merge closes the lease and requests deletion of the remote
  branch. A deletion failure is recorded as recoverable cleanup and can be
  retried; it never changes truthful merge evidence. Local worktree removal
  remains an explicit owner action after checkpoints are acknowledged.

## Security and validation

Public inputs use bounded Pydantic schemas and reject invalid Git refs,
protected/default branches for writes, case-only active collisions, repository
mismatches, absolute paths, credentials, and unexpected fields. Server
authorization is checked for every transition. API and FastMCP paths call the
same coordination functions and database transactions.

The client treats T3 and GitHub responses as untrusted external input. Only
normalized branch evidence crosses into shared storage. Destructive Git
operations are absent from the action surface.

## Verification

PostgreSQL tests cover:

- simultaneous reservations of the same case-insensitive branch;
- idempotent retry of reservation and checkout confirmation;
- default-branch and repository rejection;
- owner, participant, coordinator, and former-owner authorization;
- disconnect retention, reassignment, abandonment, and merge closure;
- stale, deleted, force-pushed, and mismatched-head handling;
- existing sessions acquiring a lease only at their next write.

Frontend and browser tests cover:

- searchable branch selection and branch creation;
- disabled protected, leased, stale, and invalid choices;
- write approval blocked until checkout confirmation;
- dirty or running move rejection;
- recoverable push failure and `needs_attention` presentation;
- matching pull-request transition to review and confirmed merge cleanup;
- keyboard operation, focus, and reduced motion.

Release evidence uses three members with different branches. It demonstrates a
duplicate lease rejection, disconnect recovery, unfinished-work reassignment,
push failure, reviewed pull requests, confirmed merges, remote-branch cleanup,
and explicit local-worktree cleanup.

## Delivery

Implement this as one coherent PR containing the model and migration,
coordination functions, API and FastMCP entry points, T3 adapter, shadcn UI,
tests, `CONTEXT.md`, `docs/spec.md`, and an ADR updating the T3 integration
boundary. Do not split it into stacked tickets or branches.

## Rejected alternatives

- A full Git client duplicates T3 and creates an unsafe destructive-command
  surface.
- Letting FastAPI run Git would require server access to private checkouts and
  credentials.
- Client-only branch ownership cannot prevent races or reject former owners.
- Automatic rebases, stashes, pulls, or force-pushes hide state changes and
  weaken review evidence.
