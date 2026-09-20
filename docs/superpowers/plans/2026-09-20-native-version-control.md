# Native Version-Control Coordination Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Add server-authoritative branch leases and a T3-backed branch picker so each deliverable has one safe owner from checkout through reviewed merge.

**Architecture:** PostgreSQL owns branch intent, leases, transitions, and concurrency. The browser uses the pinned local T3 runtime for Git and reports only normalized branch evidence; GitHub remains authoritative for PR and merge state. Existing prompt, claim, reassignment, and review flows call one focused branch coordination module.

**Tech Stack:** FastAPI, SQLModel/Pydantic, PostgreSQL/Alembic, React/TypeScript, shadcn/ui, T3 Code 0.0.40 VCS RPC, GitHub API, pytest, Playwright.

---

## File map

- `backend/app/models.py`: persisted lease table and bounded API schemas.
- `backend/app/branch_leases.py`: lease transitions, authorization, locking, and normalization.
- `backend/app/api/routes/branches.py`: member-facing branch lease endpoints.
- `backend/app/api/routes/claims.py`: reserve a branch with each Structured claim.
- `backend/app/api/routes/sessions.py`: require an active lease before Prompt writes.
- `backend/app/reassignments.py`: transfer unfinished leases.
- `backend/app/review_handoffs.py`: verify PR heads and close merged leases.
- `backend/app/integrations/github.py`: delete merged remote branches.
- `backend/connector.py`: FastMCP parity through the same coordination functions.
- `migrations/versions/m7b91dc4e6f2_add_branch_leases.py`: additive database schema.
- `frontend/src/lib/t3-vcs.ts`: validated T3 VCS transport.
- `frontend/src/components/BranchPicker.tsx`: searchable shadcn branch picker.
- `frontend/src/components/SessionRoom.tsx`: Prompt reservation and status.
- `frontend/src/components/TaskDetails.tsx`: Structured branch status.
- `frontend/src/components/AgentWorkspace.tsx`: local confirmation and publish controls.
- `tests/test_branch_leases.py`: PostgreSQL transition and race checks.
- `frontend/tests/workspace.spec.ts`: branch-to-PR browser flow.
- `docs/spec.md`, `CONTEXT.md`, `docs/adr/0009-coordinate-branches-through-t3.md`: living contracts.

### Task 1: Persist branch leases

**Files:**
- Modify: `backend/app/models.py`
- Create: `migrations/versions/m7b91dc4e6f2_add_branch_leases.py`
- Create: `tests/test_branch_leases.py`

- [x] **Step 1: Write failing PostgreSQL constraint tests**

```python
def test_open_branch_names_are_unique_case_insensitively(db, branch_context):
    db.add(branch_context.lease(branch="codex/APP-1-login"))
    db.commit()
    db.add(branch_context.lease(branch="CODEX/app-1-LOGIN"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_closed_branch_name_can_be_reserved_again(db, branch_context):
    db.add(branch_context.lease(branch="codex/APP-1-login", status="merged"))
    db.commit()
    db.add(branch_context.lease(branch="codex/APP-1-login"))
    db.commit()
```

- [x] **Step 2: Verify the tests fail**

Run: `uv run pytest tests/test_branch_leases.py -q`

Expected: import or table failure because `BranchLease` does not exist.

- [x] **Step 3: Add `BranchLease` and bounded wire schemas**

```python
class BranchLease(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint(
            "status IN ('reserved', 'active', 'review', 'merged', "
            "'needs_attention', 'reassigned', 'abandoned')"
        ),
        CheckConstraint(
            "(plan_item_id IS NOT NULL)::int + "
            "(prompt_request_id IS NOT NULL)::int = 1"
        ),
        Index(
            "uq_branchlease_open_branch",
            "workspace_id",
            "repository",
            "normalized_branch",
            unique=True,
            postgresql_where=text(
                "status IN ('reserved', 'active', 'review', "
                "'needs_attention', 'reassigned')"
            ),
        ),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    workspace_id: int = Field(foreign_key="workspace.id", index=True)
    repository: str
    branch: str
    normalized_branch: str
    plan_item_id: UUID | None = Field(default=None, foreign_key="planitem.id")
    prompt_request_id: UUID | None = Field(default=None, foreign_key="promptrequest.id")
    owner_member_id: UUID = Field(foreign_key="member.id", index=True)
    environment_key: str | None = None
    base_branch: str
    base_commit: str | None = None
    head_commit: str | None = None
    ahead_count: int = 0
    behind_count: int = 0
    status: str = "reserved"
    pending_branch: str | None = None
    normalized_pending_branch: str | None = None
    move_requested_by_id: UUID | None = Field(default=None, foreign_key="member.id")
    move_approved_by_id: UUID | None = Field(default=None, foreign_key="member.id")
    move_request_key: str | None = None
    last_error: str | None = None
    freshness_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True)))
    created_at: datetime = Field(default_factory=now, sa_column=Column(DateTime(timezone=True), nullable=False))
    confirmed_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True)))
    updated_at: datetime = Field(default_factory=now, sa_column=Column(DateTime(timezone=True), nullable=False))
    closed_at: datetime | None = Field(default=None, sa_column=Column(DateTime(timezone=True)))
```

Add a second partial unique index over workspace, repository, and
`normalized_pending_branch` where the pending branch is not null. Add
`BranchLeaseView`, `BranchReservationInput`,
`BranchCheckoutConfirmationInput`, `BranchEvidenceInput`,
`BranchMoveRequestInput`, `BranchMoveApprovalInput`, and
`BranchAbandonInput`. Forbid extra fields, bound branch strings, require
40-character hexadecimal commits, and require non-negative counts.

- [x] **Step 4: Create and verify the migration**

Run:

```bash
uv run alembic upgrade head
uv run alembic check
uv run pytest tests/test_branch_leases.py -q
```

Expected: migration check is clean and constraint tests pass.

- [x] **Step 5: Commit**

```bash
git add backend/app/models.py migrations/versions/m7b91dc4e6f2_add_branch_leases.py tests/test_branch_leases.py
git commit -m "feat: persist exclusive branch leases"
```

### Task 2: Implement lease transitions

**Files:**
- Create: `backend/app/branch_leases.py`
- Modify: `tests/test_branch_leases.py`

- [x] **Step 1: Add failing reservation and confirmation tests**

Cover idempotency, default-branch rejection, owner confirmation, stale
evidence, former-owner rejection, and retention after disconnect.

```python
def test_owner_confirms_reserved_checkout(client, branch_scenario):
    lease = branch_scenario.reserve(client, branch="codex/app-2-picker")
    response = client.post(
        f"/api/branch-leases/{lease['id']}/confirm",
        headers=branch_scenario.owner_headers,
        json={
            "confirmation_key": "confirm-1",
            "environment_key": "t3-environment-1",
            "base_commit": "a" * 40,
            "head_commit": "b" * 40,
            "ahead_count": 1,
            "behind_count": 0,
            "clean": True,
        },
    )
    assert response.status_code == 200
    assert response.json()["status"] == "active"
```

- [x] **Step 2: Verify failure**

Run: `uv run pytest tests/test_branch_leases.py -q`

- [x] **Step 3: Implement normalization, locking, and transitions**

```python
OPEN_BRANCH_STATUSES = {
    "reserved", "active", "review", "needs_attention", "reassigned"
}


def normalize_branch(value: str) -> str:
    branch = value.strip()
    if (
        not branch
        or branch.startswith("/")
        or branch.endswith("/")
        or ".." in branch
        or "@{" in branch
        or branch.endswith(".lock")
    ):
        raise HTTPException(422, "Choose a valid Git branch.")
    return branch.casefold()


def lock_branch(db: Session, workspace_id: int, repository: str, branch: str) -> None:
    key = f"{workspace_id}:{repository.casefold()}:{branch.casefold()}"
    db.connection().execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": key},
    )


def confirm_checkout(db: Session, lease: BranchLease, member: Member, data: BranchCheckoutConfirmationInput) -> None:
    if lease.owner_member_id != member.id:
        raise HTTPException(403, "Only the branch owner can confirm checkout.")
    if lease.status not in {"reserved", "reassigned", "needs_attention"}:
        raise HTTPException(409, "This branch cannot confirm checkout now.")
    if not data.clean:
        raise HTTPException(409, "Confirm a clean isolated worktree.")
    lease.environment_key = data.environment_key
    lease.base_commit = data.base_commit
    lease.head_commit = data.head_commit
    lease.ahead_count = data.ahead_count
    lease.behind_count = data.behind_count
    lease.status = "active"
    lease.last_error = None
    lease.freshness_at = now()
    lease.confirmed_at = lease.confirmed_at or now()
    lease.updated_at = now()
```

Add direct functions for reserve, refresh evidence, request move, approve move,
confirm move, transfer, review, merge, and abandon. A move reserves its pending
target when the owner requests it, records coordinator approval separately,
and changes the authoritative branch only after clean local confirmation. Each
function validates the role and current state before mutation.

- [x] **Step 4: Run tests and commit**

Run: `uv run pytest tests/test_branch_leases.py -q`

```bash
git add backend/app/branch_leases.py tests/test_branch_leases.py
git commit -m "feat: enforce branch lease transitions"
```

### Task 3: Add API routes and Structured claim integration

**Files:**
- Create: `backend/app/api/routes/branches.py`
- Modify: `backend/app/api/main.py`
- Modify: `backend/app/api/routes/claims.py`
- Modify: `backend/app/task_details.py`
- Modify: `backend/app/models.py`
- Modify: `tests/test_branch_leases.py`
- Modify: `tests/test_claims.py`

- [x] **Step 1: Add failing route and claim tests**

```python
def test_task_claim_reserves_server_branch(client, claim_scenario):
    response = claim_scenario.claim(
        client, payload={"task_id": str(claim_scenario.task.id)}
    )
    assert response.status_code == 201
    lease = response.json()["branch_lease"]
    assert lease["status"] == "reserved"
    assert lease["branch"].startswith("codex/")
```

Also prove old client-supplied `branch` and `worktree` fields are rejected and
two case-only concurrent claims cannot both succeed.

- [x] **Step 2: Verify failure**

Run: `uv run pytest tests/test_branch_leases.py tests/test_claims.py -q`

- [x] **Step 3: Add narrow branch routes**

```python
@router.post(
    "/api/branch-leases/{lease_id}/confirm",
    response_model=BranchLeaseView,
)
def confirm_branch_checkout(
    lease_id: UUID,
    data: BranchCheckoutConfirmationInput,
    member: CurrentMember,
    db: Db,
):
    lease = owned_lease(db, lease_id, member.workspace_id, lock=True)
    confirm_checkout(db, lease, member, data)
    db.add(lease)
    db.commit()
    db.refresh(lease)
    return branch_lease_view(db, lease)
```

Add list, reserve Prompt work, confirm, evidence refresh, owner move request,
coordinator move approval, move confirmation, abandon, and cleanup
acknowledgment endpoints. Each commits once.

- [x] **Step 4: Generate lease intent with each claim**

Reduce `ClaimInput` to `task_id`. Create `TaskClaim` and create or reuse the
plan task's suggested reserved lease in the existing claim transaction. Store
only server-generated logical legacy values in `TaskClaim.branch` and
`TaskClaim.worktree`. Return the lease inside `ClaimView`; idempotent retries
return the same pair.

- [x] **Step 5: Run tests and commit**

Run: `uv run pytest tests/test_branch_leases.py tests/test_claims.py -q`

```bash
git add backend/app/api/routes/branches.py backend/app/api/main.py backend/app/api/routes/claims.py backend/app/task_details.py backend/app/models.py tests/test_branch_leases.py tests/test_claims.py
git commit -m "feat: reserve branches with task claims"
```

### Task 4: Gate Prompt writes on branch confirmation

**Files:**
- Modify: `backend/app/api/routes/sessions.py`
- Modify: `backend/app/api/routes/plans.py`
- Modify: `backend/app/models.py`
- Modify: `tests/test_sessions.py`
- Modify: `tests/test_plan_review.py`
- Modify: `frontend/src/components/PlanReview.tsx`

- [x] **Step 1: Add failing Prompt tests**

```python
def test_workspace_write_cannot_start_without_active_lease(client, prompt_scenario):
    prompt = prompt_scenario.approved_write_prompt(client)
    response = client.post(
        f"/api/prompt-requests/{prompt['id']}/t3-start",
        headers=prompt_scenario.owner_headers,
        json={"start_key": "start-without-branch"},
    )
    assert response.status_code == 409
    assert "branch" in response.json()["detail"].lower()


def test_read_only_prompt_does_not_require_branch(client, prompt_scenario):
    prompt = prompt_scenario.approved_read_prompt(client)
    assert prompt_scenario.start(client, prompt).status_code == 200
```

- [x] **Step 2: Verify failure**

Run: `uv run pytest tests/test_sessions.py -q`

- [x] **Step 3: Attach Prompt leases and timeline events**

Allow the target owner to reserve a branch after approving a workspace-write
prompt. Include the lease in `PromptRequestView`. Require a fresh `active`
lease owned by the target before creating a T3 attempt. Retries reuse it.

Append bounded system events containing only lease id, branch, owner, and
status.

- [x] **Step 4: Retarget promoted work during plan approval**

Add `PlanApprovalInput` with optional `continuation_task_id`. When a promoted
session has an open Prompt branch lease, require the coordinator to select one
task from that plan. In the approval transaction, clear `prompt_request_id`,
set `plan_item_id` to the selected task, preserve the same lease id and branch,
and append provenance. Plan Review renders a shadcn task select only when the
promoted session has a lease.

- [x] **Step 5: Run tests and commit**

Run: `uv run pytest tests/test_sessions.py tests/test_plan_review.py tests/test_branch_leases.py -q`

```bash
git add backend/app/api/routes/sessions.py backend/app/api/routes/plans.py backend/app/models.py tests/test_sessions.py tests/test_plan_review.py tests/test_branch_leases.py frontend/src/components/PlanReview.tsx
git commit -m "feat: require branches for Prompt writes"
```

### Task 5: Transfer and close leases with existing workflows

**Files:**
- Modify: `backend/app/reassignments.py`
- Modify: `backend/app/review_handoffs.py`
- Modify: `backend/app/integrations/github.py`
- Modify: `tests/test_reassignment.py`
- Modify: `tests/test_review_handoff.py`

- [x] **Step 1: Add failing reassignment and review tests**

```python
def test_old_owner_cannot_update_transferred_lease(client, branch_scenario):
    lease = branch_scenario.reassigned_lease(client)
    response = branch_scenario.refresh_as_previous_owner(client, lease)
    assert response.status_code == 403


def test_matching_merged_pr_closes_lease(client, review_scenario):
    handoff = review_scenario.submit_matching_handoff(client)
    review_scenario.github_returns_merged(handoff)
    refreshed = review_scenario.refresh(client, handoff)
    assert refreshed["branch_lease"]["status"] == "merged"
```

- [x] **Step 2: Verify failure**

Run: `uv run pytest tests/test_reassignment.py tests/test_review_handoff.py -q`

- [x] **Step 3: Transfer with confirmed Linear reassignment**

Lock the lease, assign the new owner, clear environment confirmation, preserve
the expected head, and set `reassigned`. Former-owner branch mutations then
fail authorization.

- [x] **Step 4: Tie review to matching GitHub evidence**

Reject handoffs whose repository, head branch, or head SHA differs from the
lease. Enter `review` after a matching PR and `merged` only after existing
merge verification. Add a narrow GitHub ref deletion call; record deletion
failure as recoverable cleanup without reversing merge truth.

- [x] **Step 5: Run tests and commit**

Run: `uv run pytest tests/test_reassignment.py tests/test_review_handoff.py tests/test_branch_leases.py -q`

```bash
git add backend/app/reassignments.py backend/app/review_handoffs.py backend/app/integrations/github.py tests/test_reassignment.py tests/test_review_handoff.py tests/test_branch_leases.py
git commit -m "feat: transfer and close branch leases"
```

### Task 6: Add the narrow T3 VCS adapter

**Files:**
- Create: `frontend/src/lib/t3-vcs.ts`
- Create: `frontend/src/lib/t3-vcs.test.ts`
- Modify: `frontend/package.json`
- Modify: `frontend/package-lock.json`

- [x] **Step 1: Add parser and transport tests**

```typescript
import assert from "node:assert/strict";
import { test } from "node:test";

test("rejects malformed VCS refs", () => {
  assert.throws(
    () => parseVcsRefs({ refs: [{ name: 7 }] }),
    /T3 returned invalid branch data/,
  );
});

test("does not expose worktree paths", () => {
  const result = parseVcsRefs({
    refs: [
      {
        name: "codex/app-3-branch",
        current: false,
        isDefault: false,
        isRemote: true,
        remoteName: "origin",
        worktreePath: "/private/path",
      },
    ],
    isRepo: true,
    hasPrimaryRemote: true,
    nextCursor: null,
    totalCount: 1,
  });
  assert.deepEqual(result.refs[0], {
    name: "codex/app-3-branch",
    current: false,
    isDefault: false,
    isRemote: true,
    remoteName: "origin",
    checkedOut: true,
  });
});
```

- [x] **Step 2: Verify failure**

Run: `cd frontend && npm run test:unit`

- [x] **Step 3: Implement only pinned T3 VCS methods**

Add `effect@4.0.0-beta.103`, matching T3 0.0.40, and a `test:unit` script using
Node's built-in test runner with TypeScript type stripping. Use T3 0.0.40's
authenticated `/ws` Effect RPC surface for `vcs.listRefs`,
`vcs.createWorktree`, `vcs.switchRef`, VCS status refresh, and
`git.runStackedAction`. Define only bounded schemas for those methods; do not
copy T3 internals or accept arbitrary method names.

```typescript
export type T3BranchRef = {
  name: string;
  current: boolean;
  isDefault: boolean;
  isRemote: boolean;
  remoteName?: string;
  checkedOut: boolean;
};

export async function listT3Branches(
  connection: T3VcsConnection,
  projectId: string,
  query = "",
): Promise<T3BranchList>;

export async function createT3Worktree(
  connection: T3VcsConnection,
  input: { projectId: string; branch: string; baseBranch: string },
): Promise<T3CheckoutEvidence>;

export async function publishT3Branch(
  connection: T3VcsConnection,
  input: { projectId: string; actionId: string },
): Promise<T3PublishEvidence>;
```

Derive local roots inside the adapter and strip paths from every return value.
Keep T3 credentials in device session storage. Return typed unavailable, stale,
dirty, diverged, and rejected errors.

- [x] **Step 4: Run checks and commit**

```bash
cd frontend
npm run test:unit
npm run typecheck
npm run lint
cd ..
git add frontend/src/lib/t3-vcs.ts frontend/src/lib/t3-vcs.test.ts frontend/package.json frontend/package-lock.json
git commit -m "feat: connect branch controls to T3"
```

### Task 7: Add branch picker and status surfaces

**Files:**
- Create: `frontend/src/components/BranchPicker.tsx`
- Modify: `frontend/src/lib/contracts.ts`
- Modify: `frontend/src/components/SessionRoom.tsx`
- Modify: `frontend/src/components/TaskDetails.tsx`
- Modify: `frontend/src/components/AgentWorkspace.tsx`
- Modify: `frontend/src/styles.css`
- Modify: `frontend/tests/workspace.spec.ts`

- [x] **Step 1: Add a failing browser flow**

```typescript
await page.getByRole("button", { name: "Choose branch" }).click();
await expect(page.getByRole("option", { name: /main.*protected/i })).toBeDisabled();
await expect(page.getByRole("option", { name: /codex\/owned.*in use/i })).toBeDisabled();
await page.getByRole("button", { name: "Create codex/session-change" }).click();
await expect(page.getByText("Reserved")).toBeVisible();
await expect(page.getByRole("button", { name: "Run in T3" })).toBeDisabled();
```

- [x] **Step 2: Verify failure**

Run: `cd frontend && npm test -- --grep "branch lease"`

- [x] **Step 3: Build the shadcn picker**

Use existing `Button`, `Badge`, dialog, input, and list primitives. Display
local/remote state, protection, ownership, base/head, ahead/behind, freshness,
and disabled reasons. Emit only reserve or create intent; never emit a path.

- [x] **Step 4: Integrate Prompt, Structured, and Agent workspace**

Show the compact branch control in session/task headers. Reserve before a
write, perform checkout in Agent workspace, post confirmation evidence, and
show lifecycle badges. Keep detailed publish/PR controls in Agent workspace.

- [x] **Step 5: Style and verify**

Reuse existing type, focus, badge, and motion tokens; preserve keyboard and
reduced-motion behavior.

Run:

```bash
cd frontend
npm run test:unit
npm run typecheck
npm run lint
npm run build
npm test -- --grep "branch lease"
```

- [x] **Step 6: Commit**

```bash
git add frontend/src/components/BranchPicker.tsx frontend/src/lib/contracts.ts frontend/src/components/SessionRoom.tsx frontend/src/components/TaskDetails.tsx frontend/src/components/AgentWorkspace.tsx frontend/src/styles.css frontend/tests/workspace.spec.ts
git commit -m "feat: add native branch selection"
```

### Task 8: Keep FastMCP coordination equivalent

**Files:**
- Modify: `backend/connector.py`
- Modify: `tests/test_mcp_connector.py`

- [x] **Step 1: Add failing parity tests**

Prove `claim_task` returns the reserved lease, checkout confirmation uses the
same transition, and a former owner cannot report evidence after reassignment.

- [x] **Step 2: Verify failure**

Run: `uv run pytest tests/test_mcp_connector.py -q`

- [x] **Step 3: Add narrow tools using shared functions**

Expose `confirm_branch_checkout` and `report_branch_evidence`. Do not execute
Git through FastMCP. Validate input, resolve the credential member, and call
`branch_leases.py` exactly as HTTP routes do.

- [x] **Step 4: Run tests and commit**

Run: `uv run pytest tests/test_mcp_connector.py tests/test_branch_leases.py -q`

```bash
git add backend/connector.py tests/test_mcp_connector.py
git commit -m "feat: expose branch leases through FastMCP"
```

### Task 9: Update living contracts and run full verification

**Files:**
- Modify: `docs/spec.md`
- Modify: `CONTEXT.md`
- Create: `docs/adr/0009-coordinate-branches-through-t3.md`
- Modify: `README.md`
- Modify: `AGENTS.md`

- [x] **Step 1: Update documentation**

Replace session-level branch language with task/prompt leases. Define `branch
lease`, document roles and lifecycle, record the pinned T3 VCS RPC boundary,
and add local and Windows verification commands.

- [x] **Step 2: Run backend verification**

```bash
uv run ruff check backend tests migrations
uv run ruff format --check backend tests migrations
uv run ty check backend
uv run alembic check
uv run pytest
```

Expected: every command passes against PostgreSQL.

- [x] **Step 3: Run frontend and desktop verification**

```bash
cd frontend
npm run test:unit
npm run typecheck
npm run lint
npm run build
npm test
cd ../desktop
npm run lint
npm run typecheck
npm test
```

Expected: every command passes. Windows CI covers Electron packaging.

- [x] **Step 4: Inspect and commit docs**

```bash
git diff --check
git status --short
git add docs/spec.md CONTEXT.md docs/adr/0009-coordinate-branches-through-t3.md README.md AGENTS.md
git commit -m "docs: govern native branch coordination"
```

- [x] **Step 5: Push one branch and open one PR**

```bash
git push origin codex/native-version-control
gh pr create --base main --head codex/native-version-control
```

The PR reports PostgreSQL race evidence, T3 boundary changes, browser checks,
remaining Windows live evidence, and the absence of destructive Git controls.
