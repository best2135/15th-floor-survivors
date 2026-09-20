# Specification: collaborative Codex workspace

> Audience: Users, contributors, and maintainers reviewing approved behavior.

## Product

Build a private collaborative development workspace for three teammates. Each
member runs and authenticates Codex on their own Windows computer. The shared
application connects those local environments so the team can discuss work,
route prompts, review agent activity, collect ideas, and move risky work into
the existing evidence-driven delivery workflow.

The application is a Codex-first workspace rather than a project-management
dashboard. Its interface uses the project/session composition of T3 Code with
the neutral black typography, density, borders, motion, and restraint of
Linear. It has one React interface for the web and Electron desktop app.

## Product boundaries

- One private workspace, one GitHub repository, one Linear team, and three
  members remain the version-one boundary.
- One member owns one local environment and their own Codex account, usage,
  filesystem, provider thread, permissions, and terminal.
- The shared FastAPI service owns team sessions, prompts, approvals, shared
  messages, ideas, coordination state, and durable event ordering.
- GitHub owns code review, checks, diffs after publication, and merge evidence.
- Linear receives only human-approved tasks from Structured delivery. Ideas,
  chat messages, and Prompt sessions never publish directly to Linear.
- FastMCP remains a compatibility path for work started in normal Codex clients.
  A version-pinned T3 Code server is the primary local runtime and owns its
  Codex App Server integration.

## Workflows

Every shared session chooses one workflow before execution begins.

### Prompt session

Prompt sessions support discussion, ideas, read-only agent requests, and small
code changes without a formal plan. Messages only invoke an agent through an
explicit member mention. A request targeting another member's agent waits for
that environment owner to approve, edit, or decline it.

The first owner-approved write reserves one server-authoritative branch lease
for the deliverable. The owner confirms an isolated T3 worktree before Codex
starts. Each repository branch has one writer; disconnects and failed runs
retain the lease until merge, abandonment, or authorized reassignment. A quick
code change still requires a visible diff, project checks, and peer-reviewed PR
before integration.

The application suggests promotion when work spans owners, changes a shared
contract, introduces dependencies, or needs multiple PRs. Only the coordinator
can promote a Prompt session into Structured delivery.

### Structured delivery

Structured delivery preserves the existing workflow: Codex proposes tasks;
the coordinator edits and approves the plan; Linear issues and blocking
relations synchronize durably; owners claim eligible tasks; agents acknowledge
context, report progress and blockers, and hand off PRs; GitHub checks, peer
approval, and confirmed merge provide completion evidence.

Unmerged prerequisites block work unless the coordinator approves an early
start against a shared contract. Direct Linear changes and resolved scope or
contract decisions produce reviewable context revisions. Affected agents must
acknowledge the new revision before reporting or handoff.

Promotion carries selected messages, accepted ideas, decisions, summaries,
referenced files, and diff metadata into a proposed plan. It does not copy the
entire room transcript into every task.

## Shared sessions

- The creator selects a project, title, workflow, participants, and read-only
  or workspace-write intent. All members can read project sessions; only
  participants can submit prompts or approve execution.
- A room contains one server-ordered human timeline and one private provider
  thread per participating environment. Selected safe agent events appear in
  the shared timeline.
- Sent messages become immutable after another message or run references them.
  Corrections are new messages. Redaction leaves an attributed tombstone.
- Long rooms use a visible, versioned summary plus pinned messages, accepted
  ideas, decisions, current diff metadata, and recent conversation.
- Sessions archive indefinitely for the private MVP. Retention automation and
  permanent deletion are deferred.

## Prompt execution

An execution request moves through:

`draft → waiting_for_owner → approved → starting → running`

It finishes as `needs_input`, `completed`, `failed`, `cancelled`, or
`interrupted`. Each retry is a new attempt under the original request.

- The requester may suggest a model and reasoning level; the environment owner
  confirms a combination reported by their local Codex installation.
- Read-only and workspace-write are the only permission modes in version one.
- Only the environment owner answers Codex permission prompts or directly
  cancels its process. The coordinator may request cancellation.
- T3 permission waits appear as `needs_input` in the shared Session. The owner
  opens the linked Agent workspace and uses T3's native approval controls;
  resolving the request returns the shared attempt to `running`.
- `@all` is limited to read-only brainstorming, review, estimates, and
  alternatives. Write requests name an explicit owner.
- A disconnected target keeps the request waiting. Reconnection requires owner
  approval; it never executes an old request automatically.
- A locally linked T3 thread reserves one durable attempt before dispatch. The
  attempt ID is also the T3 command ID, so retries reconcile instead of running
  the same approved prompt twice.
- An interrupted run preserves its provider thread, branch/worktree, last
  committed event, and safe checkpoint metadata. The owner chooses resume,
  retry, clean attempt, or abandon.

## Local environments

Each member connects an authenticated T3 Code environment using a local-only
URL or T3's remote connection flow. The browser or Electron client keeps that
environment connection alongside its authenticated connection to the shared
service. Members do not open public inbound ports.

The T3 Code environment owns Codex App Server, provider threads, filesystem
access, Git, terminals, worktrees, checkpoints, diffs, pull-request tooling,
and provider credentials. The client reports only approved normalized events
to the shared service. Absolute local paths and provider credentials stay
local. Project identity uses the normalized Git remote; each device privately
maps it to a checkout.

Electron manages the local T3 process and usage reporter while open. An optional visible background mode
may be added after the foreground Windows flow is verified.

## Version control

T3 owns local Git execution. The shared service owns normalized branch intent,
exclusive leases, permissions, and lifecycle. A lease belongs to one Structured
task or the first approved Prompt write. The repository default branch is
read-only; the app suggests `codex/<task-id>-<short-slug>` and lets the owner
choose an unclaimed local or remote branch.

The lifecycle is `reserved → active → review → merged`, with
`needs_attention`, `reassigned`, and `abandoned` recovery states. PostgreSQL
prevents case-insensitive branch collisions. The coordinator assigns or moves
intent; the environment owner confirms checkout. Reassignment transfers the
same branch and rejects former-owner evidence.

The interface exposes selection, creation, refresh, comparison, push, and PR
actions backed by pinned T3 VCS RPC. Rebase, reset, stash, cherry-pick,
force-push, conflict editing, and arbitrary Git commands remain in T3. Local
paths and credentials never enter shared storage.

Branch changes, divergence, handoff, review, merge, and failures appear as
bounded shared events. Stale, deleted, force-pushed, dirty, or unavailable
state blocks writes. A matching GitHub PR enters review; confirmed merge closes
the lease and requests remote branch deletion. Local worktree removal remains
an explicit owner action.

## Shared output and artifacts

The local T3 bridge may publish assistant messages, tool names, permission state,
safe command summaries, selected bounded output, changed-file metadata, and
final results. It filters credentials, environment variables, authentication
responses, credential files, and detected secrets before upload. Hidden model
reasoning and unrestricted terminal history never enter the shared service.

Uncommitted diffs remain on the owning environment and are fetched on demand by
authorized participants. The shared service stores changed-file metadata and
checkpoint identifiers. GitHub becomes the durable diff source after PR
publication.

Small intentional uploads may include images, Markdown or text, PDFs, GitHub
links, Linear links, and repository-file references. Executables, credential
files, environment files, repository archives, and oversized uploads are
rejected.

## Ideas

Ideas are internal project cards with an author, discussion, and
`draft`, `accepted`, or `rejected` state. Members edit their own drafts; the
coordinator changes status. Accepted ideas may explicitly start a Prompt
session or create a Structured delivery proposal. Converted work retains its
source idea and accepted revision. Ideas never synchronize to Linear.

## Usage and presence

Each local usage reporter reads its own Codex usage snapshot and sends only
normalized session/weekly remaining percentages, reset times, availability,
and freshness. It cannot receive prompts or access the repository. Sharing is
an explicit opt-in enabled by default for this private team. A member may show
`Private`; missing data shows `Unknown`.

Refresh occurs on connection, before and after a run, and no more than every
five minutes while connected. Data is `Stale` after ten minutes. Below 20%
remaining shows `Low`; zero blocks new requests until reset. Usage informs
planning but never automatically routes or reassigns work.

Presence keeps human connection, environment connection, active run, last
agent event, and usage freshness as separate facts.

## Interface

- Left sidebar: projects and recent sessions.
- Center: Prompt chat or Structured delivery activity with a shared composer.
- Agent workspace: the member's embedded T3 Code interface for local Codex,
  terminal, diff, checkpoint, and Git work.
- Right panel: participants, internal ideas, context, decisions, and usage.
- Session header: workflow, repository, branch, and run state.
- Expandable drawer: diffs, checks, and bounded terminal results.
- Project settings: members, invitations, devices, Linear, GitHub, and Codex.

Use shadcn/ui primitives and project tokens. The interface is dark-first and
neutral; color is limited to compact semantic status. It supports light mode,
keyboard navigation, responsive phone review, accessible focus, and reduced
motion.

## Reliability and security

- Persist messages, commands, approvals, run events, projections, and accepted
  command receipts in PostgreSQL with idempotency keys and server sequence
  numbers. Acknowledgment means intent committed, not execution completed.
- Local environments reconnect from their last sequence number. External I/O
  happens after intent is durable and reports results back as new events.
- Use Argon2 member passwords, HttpOnly sessions, explicit origins, encrypted
  provider and device credentials, TLS, and server-side authorization for every
  command. Shared content is access-controlled but not end-to-end encrypted;
  the workspace operator can access it.
- Running without events for ten minutes becomes `Possibly stalled`; PR review
  after 24 hours becomes `Review overdue`; repeated failed attempts become
  `Needs intervention`. These states never cancel or reassign automatically.
- Plan approval requires bounded behavioral tasks, independent verification,
  declared contracts/dependencies, and an integration owner. Every acceptance
  criterion maps to an automated check, manual result, external link, or
  coordinator-approved exception.
- Semantic overlap warnings use declared or derived API routes, database
  tables/migrations, shared types/contracts, domain concepts, configuration,
  and UI flows. Inference remains a warning; explicit contracts and
  dependencies are authoritative.

## First release acceptance

1. Three Windows members pair their own Codex environments without sharing
   provider credentials or local paths.
2. Members enter one Prompt session, see distinct human/environment presence
   and fresh opt-in usage, and route owner-approved read and write requests.
3. The room streams safe output, handles permission/input waits, preserves an
   interrupted attempt, and resumes without duplicate commands.
4. A quick write request uses an isolated worktree, visible diff, project
   checks, peer-reviewed PR, and confirmed merge.
5. The team creates and discusses an internal idea, accepts it, and explicitly
   converts it into another session while preserving provenance.
6. A larger Prompt session promotes into Structured delivery and completes the
   existing Linear/dependency/context/decision/GitHub workflow.
7. Usage exhaustion blocks new work truthfully; private, stale, and disconnected
   usage states remain distinct.
8. Browser and Electron share the same core interface. Windows Credential
   Manager, restart, Codex App Server, Codex CLI/FastMCP compatibility, light
   and dark themes, keyboard use, and reduced motion are verified on Windows.
9. Three members select separate branches, a duplicate lease is rejected,
   unfinished work transfers without granting two writers, and reviewed merges
   close and clean up branch leases truthfully.

## Deferred

- General multi-tenant SaaS, billing, arbitrary team sizes, and multiple
  repositories.
- Providers other than Codex, native mobile apps, automatic task routing,
  automatic reassignment, and unattended execution after reconnect.
- Public ideas, direct idea-to-Linear publication, workflow builders, plugin
  marketplaces, unrestricted remote shell, and unrestricted permission mode.
- Custom end-to-end encryption, email/Slack/mobile notifications, and retention
  automation.
