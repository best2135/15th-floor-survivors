# Collaborative Codex workspace

> Audience: Contributors, maintainers, and coding agents using canonical terms.

Shared language for coordinating a three-person team and its coding agents.

## Language

**Team member**:
A human participant working on the shared project with a primary coding agent on their own computer.
_Avoid_: Agent when referring to a human

**Primary agent**:
The coding agent a team member uses to carry out assigned work. It may delegate parts of that work to subagents.

**Approved batch**:
A set of tasks a human has authorized for execution. Approval allows agents to claim eligible tasks within that set; it does not authorize merging or changes to scope or shared contracts.

**Task owner**:
The team member accountable for a task, as recorded in Linear. Once approved, ownership remains fixed until explicitly reassigned.

**Satisfied dependency**:
A prerequisite whose work has merged, or for which a human has explicitly authorized dependent work against an agreed shared contract.

**Context package**:
The curated requirements, decisions, dependencies, contracts, upstream changes, blockers, and evidence supplied for a task.

**Context revision**:
An identifiable version of a task's context package. An agent's acknowledgment records which version it has accepted for its work.

**Coordinator**:
The designated team member who approves batches and resolves scope or shared-contract decisions affecting multiple tasks.

**Decision queue**:
The shared list of unresolved matters requiring human judgment to move work forward.

**Work session**:
A member-started interaction with their primary agent that can retrieve and claim approved work. Starting a session does not transfer control of the agent's conversation to the coordination app.

**Prompt session**:
A shared room for discussion, internal ideas, owner-approved Codex requests, and lightweight delivery without a formal plan.

**Structured delivery**:
A shared session using approved tasks, Linear synchronization, dependencies, context revisions, and GitHub evidence.

**Local environment**:
A member-owned computer running Codex App Server against a private checkout. It owns provider credentials, files, Git, terminals, and permission decisions.

**Prompt request**:
An explicit request targeting one member's local agent. The environment owner approves its final prompt, model, permission mode, and worktree before execution.

**Branch lease**:
The server-authoritative right for one member and local environment to write one
repository branch for a specific task or approved Prompt deliverable. A lease
survives disconnects and failed runs, transfers only through explicit
reassignment, and closes after confirmed merge or abandonment.

**Shared event**:
A server-ordered human message, approval, normalized agent update, idea change, or workflow event intentionally visible to the team.

**Idea**:
An internal project proposal that may become a Prompt session or Structured delivery. Ideas never publish directly to Linear.
