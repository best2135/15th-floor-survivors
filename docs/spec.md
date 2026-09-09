# Specification: agent team coordination app

## Problem Statement

Three teammates working on one project use Codex on separate Windows computers. They need to know what each person should work on, which dependencies are satisfied, and which decisions or changes affect their agents. Manually passing tickets and conversations between people creates stale context, duplicated work, and avoidable coordination effort.

Linear remains useful for project management, but this team needs additional coordination between its project records and local coding sessions. The desired product provides that coordination while matching Linear's interface quality, typography, scrolling, and motion.

## Solution

Build a private coordination workspace for three team members, one coordinator, one Linear team, and one GitHub repository. The coordinator's Codex proposes a dependency-aware plan. A human edits and approves it in the app, creating the corresponding Linear issues and authorizing an approved batch.

Each member manually starts a work session in their existing Codex interface. Through MCP coordination tools, the primary agent claims its owner's eligible work, receives a curated context package, acknowledges its context revision, and reports progress, blockers, and review handoffs. The main view shows who is working on what, what is blocked, and what needs a decision. GitHub checks, peer review, and human merges govern completion.

Provide the same React interface in the browser and an installable Windows Electron wrapper. Keep coding conversations in Codex and source code local by default. Coordination is cooperative during local editing: the service can reject invalid claims and stale handoffs, but cannot forcibly pause an existing Codex conversation.

## User Stories

1. As a coordinator, I want a private workspace for three team members, so that project coordination stays within our team.
2. As a coordinator, I want to invite members and connect our Linear team and GitHub repository, so that work refers to the correct project records.
3. As a team member, I want setup guidance for Windows Codex and Codex CLI, so that my existing coding tool can use the coordination service.
4. As a coordinator, I want my existing Codex to propose a plan from an approved feature spec, so that planning does not require a separate model service.
5. As a coordinator, I want to inspect tasks, acceptance criteria, dependencies, owners, and shared contracts before publication, so that I can correct the plan.
6. As a coordinator, I want ownership suggestions based on related work and availability, so that assignments preserve useful context.
7. As a coordinator, I want to edit suggested owners and approve a batch, so that automation operates within explicit human authorization.
8. As a coordinator, I want invalid dependency cycles identified before approval, so that the plan can actually be executed.
9. As a coordinator, I want approved tasks synchronized to Linear without duplicate issues, so that Linear remains a trustworthy project view.
10. As a team member, I want to start work in my existing Codex interface, so that I can keep using its conversation and coding experience.
11. As a primary agent, I want to claim only my owner's eligible tasks from an approved batch, so that I do not work on unauthorized or blocked tasks.
12. As a team member, I want competing claims prevented, so that two sessions cannot both execute the same task.
13. As a primary agent, I want a context package containing the spec, acceptance criteria, dependencies, contracts, upstream changes, blockers, and evidence links, so that I can implement with relevant shared context.
14. As a primary agent, I want to read repository instructions and relevant code locally, so that task context remains grounded in the actual implementation.
15. As a team member, I want each active task isolated in a branch/worktree, so that concurrent work stays manageable.
16. As a team member, I want warnings about likely overlapping changes, so that I can coordinate before integration problems grow.
17. As a primary agent, I want unmerged prerequisites to block dependent work by default, so that I do not assume unfinished code exists.
18. As a coordinator, I want to explicitly approve an early start against an agreed contract, so that safe parallel work remains possible.
19. As a team member, I want to see the reason a task is waiting or eligible, so that dependency decisions are understandable.
20. As a team member, I want to report progress and blockers from Codex, so that colleagues do not need repeated status messages.
21. As a coordinator, I want a team overview grouped by member, so that I can see ownership, activity, review handoffs, and blockers together.
22. As a coordinator, I want a shared decision queue, so that cross-task scope and contract questions receive human attention.
23. As a team member, I want task details to connect context, dependencies, execution updates, verification evidence, and the PR, so that I can understand work without reconstructing it from chat.
24. As a team member, I want a supporting dependency view, so that I can inspect relationships without making a graph my primary workspace.
25. As a primary agent, I want changed shared contracts to flag affected work for reassessment, so that I can reconsider implementation assumptions.
26. As a coordinator, I want approved context preserved with a visible change comparison, so that reassessment is based on evidence.
27. As a team member, I want the last acknowledged context revision visible, so that I can distinguish current work from potentially stale work.
28. As a primary agent, I want to acknowledge revised context before handing off affected work, so that the service can reject stale review submissions.
29. As a team member, I want unrelated work to remain available during reassessment, so that one changed contract does not stop the whole team.
30. As a coordinator, I want substantive Linear edits to trigger reassessment, so that direct changes to requirements, ownership, or dependencies cannot bypass approval.
31. As a team member, I want comments and cosmetic edits to avoid unnecessary blocking, so that routine communication does not interrupt work.
32. As a team member, I want ownership preserved when my computer disconnects, so that silence does not cause duplicate execution.
33. As a coordinator, I want stale connectivity shown as unknown execution state with last reported activity, so that I do not mistake disconnection for completion.
34. As a team member, I want queued context updates available after reconnection, so that I can resume against current decisions.
35. As a coordinator, I want reassignment to account for unfinished work and invalidate the old owner's claim, so that previous sessions cannot continue submitting authoritative updates.
36. As a primary agent, I want to submit a PR and verification evidence for review, so that finishing implementation is distinct from completing the task.
37. As a reviewer, I want to review another member's PR alongside required GitHub checks, so that merging remains a human quality decision.
38. As a team member, I want confirmed merges to update the shared view and Linear, so that downstream work is released on reliable evidence.
39. As a coordinator, I want manual Linear status changes to remain separate from merge evidence, so that changing a label cannot falsely complete work.
40. As a coordinator, I want merges that bypass review or checks visibly flagged, so that the app reflects both actual code state and policy violations.
41. As a primary agent, I want to claim my owner's next eligible task after a review handoff, so that an approved work session can continue without repeated assignment.
42. As a primary agent, I want to report that no eligible work remains and stop, so that the system does not imply an unattended background agent is still running.
43. As a team member, I want visible synchronization failures and safe retries, so that partial provider failures do not silently corrupt task state.
44. As a team member, I want source code, credentials, and full conversations kept out of shared context by default, so that only necessary coordination material is shared.
45. As a coordinator, I want approval and membership enforced by the service, so that agents cannot approve themselves or impersonate other owners.
46. As a team member, I want Linear-like typography, density, menus, transitions, and scrolling, so that the app feels familiar and polished.
47. As a team member, I want light and dark themes, keyboard navigation, and reduced-motion support, so that I can work comfortably and accessibly.
48. As a team member, I want clear loading, empty, error, offline, and reassessment states, so that I always understand what is happening and what to do next.
49. As a team member, I want the same core workflow in the browser and Windows desktop app, so that installation does not change how the product works.
50. As a coordinator, I want a real feature demonstrated across our three computers, so that release success proves actual coordination rather than a simulated dashboard.

## Implementation Decisions

### Ownership and execution

- Linear owns project plans, specs, tasks, human owners, and visible task status. The app owns execution details, approvals, context revisions, and coordination decisions. GitHub owns code, PRs, checks, and merge evidence. Avoid independently editable assignment copies.
- Development of this app is tracked in GitHub Issues; this is separate from the product's Linear integration.
- The coordinator approves batches and cross-task scope or contract changes. Owners make ordinary implementation decisions. Another team member reviews a PR before human-approved merge.
- Members manually start existing Windows Codex work sessions. MCP supplies coordination tools; the app does not own the conversation or forcibly control local editing. Agents may use subagents under the primary agent's responsibility.
- An active session can continue to its owner's next eligible task in the approved batch after a review handoff. When none is ready, it reports that and stops.
- Preserve ownership on disconnection. Connection freshness, workflow state, dependency eligibility, and context validity are separate facts. Show last reported activity rather than invented progress percentages or live reasoning.
- Default dependency satisfaction is confirmed merge. A human can approve a named early-start exception against an agreed contract. Reject dependency cycles before approval.
- Shared-contract changes and substantive direct Linear edits require reassessment of affected work. Preserve approved context, show the difference, and require revised acknowledgment. Cosmetic changes do not block work. During editing, agent compliance is cooperative; coordination actions are validated by the service.

### Backend and data

- Use one Python FastAPI application for the HTTP API, MCP access, coordination rules, and provider integrations. Share ordinary coordination functions between entry points rather than introducing a generic workflow engine or repository/service framework.
- Use SQLModel and Pydantic for persistence models and validated public inputs/outputs. Separate writable/public fields from protected stored fields. Model construction alone is not the external-input validation boundary.
- Use PostgreSQL for durable coordination data, transaction-safe claims, constraints, and retryable provider operations. Use Alembic for persistent schema changes and uv for locked Python environments and dependencies.
- Store the minimum relationships needed for workspace members, plan proposals and approved batches, external task references, dependencies and exceptions, claims/work sessions, context revisions and acknowledgments, decisions, review evidence, and pending synchronization. These are domain records, not a requirement for one table or module per noun.
- Claims atomically validate membership, ownership, approved scope, dependency eligibility, context validity, and absence of an active competing claim. Bind acknowledgments and handoffs to the task, claim, and context revision. Replacement owners invalidate old claims.
- Start with synchronous SQLModel sessions scoped to a request or unit of work, using normal FastAPI routes for blocking database operations. Use async I/O where supported without blocking the event loop or sharing sessions across concurrent tasks. Database transactions and constraints protect correctness across processes.
- Preserve retryable integration operations in PostgreSQL; add a small worker when needed. Required delivery must survive process restarts. Celery and Redis remain deferred until a concrete workload justifies them.
- Configure explicit CORS origins when the frontend and API differ in origin. Authenticate and authorize members and agent connections on the server independently of CORS. Keep credentials out of public models, context packages, client bundles, and routine logs.
- Treat provider events as potentially duplicate, delayed, or out of order. Make retries idempotent. Keep affected tasks unavailable while required plan synchronization is incomplete, and expose recovery state.
- Confirm GitHub merge state before completing work. If a merge bypasses required checks or review, reflect the real merge and flag the violation rather than reporting compliant completion.
- Hosting, authentication provider, exact sync transport, and optional Docker usage remain implementation choices. No paid infrastructure or separate planning-model service has been selected.

### Interface and desktop

- Use React and TypeScript with Tailwind CSS and shadcn/ui. Electron is a thin Windows wrapper sharing the same core interface with the web app.
- Provide team overview, editable plan review, task detail, supporting dependency view, workspace setup, and a shared decision queue. These can be views/panels rather than separate modules.
- Task details expose context revisions, prerequisites and exceptions, reported execution updates, branch/worktree references, decisions, PRs, and verification evidence.
- Use Linear's product interface as the concrete reference for typography, spacing, density, colors, scrolling, menus, and motion. Inter and Inter Display are documented historical references; verify current visual behavior before claiming an exact match. Do not substitute generic shadcn defaults or invent exact Linear tokens.
- Validate the main team view and task-detail interaction visually before expanding all screens. Support light/dark themes, keyboard navigation, reduced motion, and non-success states.
- Use isolated task branches/worktrees, warn about likely overlapping edits, and coordinate shared contracts. Refresh from main and verify before merge; no file-lock service or automated conflict resolver is planned.
- Keep repository operating instructions concise and grounded in actual commands once application setup exists. Preserve the domain glossary and accepted architecture decisions. Add abstractions only when real callers need them and comments only for non-obvious constraints.

## Testing Decisions

The user confirmed the following testing boundaries. The repository currently contains documentation only: there is no application code, existing test seam, test framework configuration, or prior test implementation to reuse.

- **Primary boundary: the public coordination service.** Exercise observable HTTP/MCP operations against an isolated real PostgreSQL database. Assert authorization, responses, visible state, and effects rather than helper calls, ORM implementation details, or internal class structure. Both entry points must enforce the same rules; focus shared scenarios on the public service and add small protocol checks for MCP-specific behavior rather than duplicating the whole suite.
- **External provider boundary:** replace Linear/GitHub network responses with controlled test responses for failures, duplicates, retries, and out-of-order events. Keep our persistence and coordination logic real. Use live integrations in the release demonstration; simulated providers alone do not establish release acceptance.
- **User interface boundary:** a small browser interaction suite covers the main team view, task details, plan approval, decisions, keyboard behavior, and non-success states. Human comparison with Linear validates fonts, layout, scrolling, and motion; screenshots alone cannot validate transitions.
- **Windows release boundary:** verify the installable Electron app and real Codex/MCP handoffs on the team's Windows computers. Linux development checks do not substitute for Windows validation.
- These boundaries do not require new test-only abstraction layers. Prefer a small set of behavior-focused tests at these boundaries over per-function suites. Keep concurrency checks on PostgreSQL; SQLite does not prove the same transaction semantics.

### Required acceptance scenarios

| ID | Passing result |
| --- | --- |
| A1 | A Codex-generated plan can be edited, approved, and synchronized to matching Linear issues with owners and dependencies. Retrying creates no duplicates. |
| A2 | Three Windows members can claim only their eligible approved work. Concurrent claims cannot both succeed. |
| A3 | An unmerged prerequisite blocks claims until confirmed merge, except for a documented human-approved contract exception. Cyclic plans cannot be approved. |
| A4 | Changed contracts flag affected work, show the context difference, and require revised acknowledgment. Stale handoffs are rejected without claiming that local editing was forcibly paused. |
| A5 | A disconnected owner retains ownership; freshness and unknown execution are visible. Reconnection exposes queued updates. Reassignment invalidates the old claim. |
| A6 | A PR and verification evidence move work to review. Another member reviews, required checks pass, and a human merges. Confirmed merge updates the app and Linear and releases eligible dependents. Bypassed review/checks are flagged. |
| A7 | After handoff, the active session can claim its owner's next eligible task in the approved batch. No ready work produces a report and stop, not an implied unattended restart. |
| A8 | Substantive direct Linear edits require reassessment; cosmetic changes do not. A manual Done status cannot replace GitHub evidence or authorize execution. |
| A9 | Members and agents cannot impersonate other owners, approve themselves through agent tools, or access unauthorized records. Malformed input and protected-field writes are rejected. |
| A10 | Human review approves representative team/task interfaces against Linear, including light/dark typography, scrolling, menus, motion, keyboard access, and reduced motion. |
| A11 | The Windows Electron installation and browser support the same core workflow. Actual Codex integration is verified on Windows. |

The release demonstration uses one real feature spanning all three computers and covers planning, dependency blocking, context change, disconnection, and reviewed merges. A simulated dashboard alone does not pass.

## Out of Scope

- Replacing Linear or GitHub, or maintaining a second independently editable assignment system.
- Hosting full coding conversations, automatically opening existing Codex desktop chats, or forcibly pausing local edits.
- Unattended wakeups, continuous background agents, automatic merge/conflict resolution, or automated ideation and deployment.
- Separate AI subscriptions for planning, multiple coding-agent vendors, public signup/billing, or multi-organization administration.
- Linux/macOS desktop release support or multiple-repository coordination in version one.
- Generic workflow engines, plugin marketplaces, unnecessary abstraction layers, speculative Redis/Celery infrastructure, or file-lock services.

## Further Notes

The product decisions, including the later Python stack choice, and testing boundaries have been approved by the user. This specification is ready for decomposition into implementation tickets.

Implementation should begin by verifying a Windows Codex/MCP handoff, validating the representative Linear-referenced interface, and delivering one real end-to-end task. Extend that path to the three-member dependency and reassessment scenarios, then package Windows and run the release demonstration. Later implementation tickets must be self-contained, identify blocking dependencies, and preserve this scope.

Exact current Linear visual/motion measurements, live Windows integration evidence, hosting, and authentication setup remain implementation work. Do not silently replace unknowns with unsupported promises.

Primary references: [Linear's interface refresh](https://linear.app/now/behind-the-latest-design-refresh), [Linear's redesign breakdown](https://linear.app/now/how-we-redesigned-the-linear-ui), [Codex MCP](https://developers.openai.com/codex/mcp), [FastAPI and SQLModel](https://fastapi.tiangolo.com/tutorial/sql-databases/), [FastAPI concurrency](https://fastapi.tiangolo.com/async/), and [uv projects](https://docs.astral.sh/uv/guides/projects/).
