from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from backend.app.branch_leases import confirm_checkout, normalize_branch
from backend.app.core.db import engine
from backend.app.models import (
    BranchCheckoutConfirmationInput,
    BranchLease,
    CollaborationSession,
    Member,
    PromptRequest,
)
from tests.scenarios import connect_test_github, setup_coordinator


def prompt_lease(
    db: Session,
    member: Member,
    branch: str,
    status: str = "reserved",
):
    session = CollaborationSession(
        workspace_id=member.workspace_id,
        session_key=f"branch-{uuid4()}",
        title="Branch coordination",
        workflow="prompt",
        permission_mode="workspace_write",
        created_by_id=member.id,
    )
    db.add(session)
    db.flush()
    prompt = PromptRequest(
        session_id=session.id,
        request_key=f"prompt-{uuid4()}",
        requester_member_id=member.id,
        target_member_id=member.id,
        prompt="Implement the branch picker.",
        permission_mode="workspace_write",
    )
    db.add(prompt)
    db.flush()
    return BranchLease(
        workspace_id=member.workspace_id,
        repository="best2135/15th-floor-survivors",
        branch=branch,
        normalized_branch=branch.casefold(),
        prompt_request_id=prompt.id,
        owner_member_id=member.id,
        reservation_key=f"reserve-{uuid4()}",
        base_branch="main",
        status=status,
    )


def test_open_branch_names_are_unique_case_insensitively():
    workspace = setup_coordinator()
    with Session(engine) as db:
        member = db.exec(
            select(Member).where(Member.id == workspace.member["id"])
        ).one()
        db.add(prompt_lease(db, member, "codex/APP-1-login"))
        db.commit()

    with Session(engine) as db:
        member = db.exec(
            select(Member).where(Member.id == workspace.member["id"])
        ).one()
        db.add(prompt_lease(db, member, "CODEX/app-1-LOGIN"))
        with pytest.raises(IntegrityError):
            db.commit()


@pytest.mark.parametrize(
    "branch",
    ["main..fix", "/absolute", "trailing/", "bad branch", "topic.lock"],
)
def test_invalid_branch_names_are_rejected(branch):
    with pytest.raises(HTTPException) as error:
        normalize_branch(branch)
    assert getattr(error.value, "status_code", None) == 422


def test_owner_confirms_reserved_checkout():
    workspace = setup_coordinator()
    with Session(engine) as db:
        member = db.exec(
            select(Member).where(Member.id == workspace.member["id"])
        ).one()
        lease = prompt_lease(db, member, "codex/app-2-picker")
        db.add(lease)
        db.commit()
        db.refresh(lease)
        confirmation = BranchCheckoutConfirmationInput(
            confirmation_key="confirm-1",
            environment_key="t3-environment-1",
            base_commit="a" * 40,
            head_commit="b" * 40,
            ahead_count=1,
            behind_count=0,
            clean=True,
        )
        confirm_checkout(lease, member, confirmation)
        db.add(lease)
        db.commit()
        db.refresh(lease)
        assert lease.status == "active"
        assert lease.environment_key == "t3-environment-1"
        assert lease.head_commit == "b" * 40

        confirm_checkout(lease, member, confirmation)


def test_another_member_cannot_confirm_checkout():
    workspace = setup_coordinator()
    with Session(engine) as db:
        owner = db.exec(
            select(Member).where(Member.id == workspace.member["id"])
        ).one()
        teammate = Member(
            workspace_id=owner.workspace_id,
            name="Alice",
            email="alice@example.com",
            password_hash="not-used-in-this-test",
        )
        lease = prompt_lease(db, owner, "codex/app-3-owner")
        db.add(teammate)
        db.add(lease)
        db.commit()
        db.refresh(lease)
        with pytest.raises(HTTPException) as error:
            confirm_checkout(
                lease,
                teammate,
                BranchCheckoutConfirmationInput(
                    confirmation_key="confirm-2",
                    environment_key="t3-environment-2",
                    base_commit="a" * 40,
                    head_commit="b" * 40,
                    ahead_count=0,
                    behind_count=0,
                    clean=True,
                ),
            )
        assert getattr(error.value, "status_code", None) == 403


def test_prompt_owner_reserves_and_confirms_branch_through_api():
    workspace = setup_coordinator()
    client = workspace.coordinator
    member_id = workspace.member["id"]
    connect_test_github(member_id)
    session = client.post(
        "/api/collaboration-sessions",
        json={
            "session_key": "branch-api",
            "title": "Branch API",
            "workflow": "prompt",
            "permission_mode": "workspace_write",
            "participant_ids": [member_id],
        },
    ).json()
    prompt = client.post(
        f"/api/collaboration-sessions/{session['session']['id']}"
        "/prompt-requests",
        json={
            "request_key": "branch-api-write",
            "target_member_id": member_id,
            "prompt": "Implement the branch picker.",
            "permission_mode": "workspace_write",
        },
    ).json()
    assert (
        client.post(f"/api/prompt-requests/{prompt['id']}/approve").status_code
        == 200
    )
    protected = client.post(
        f"/api/prompt-requests/{prompt['id']}/branch-lease",
        json={"reservation_key": "reserve-main", "branch": "main"},
    )
    assert protected.status_code == 409

    reserved = client.post(
        f"/api/prompt-requests/{prompt['id']}/branch-lease",
        json={
            "reservation_key": "reserve-picker",
            "branch": "codex/branch-picker",
        },
    )
    assert reserved.status_code == 200, reserved.text
    lease = reserved.json()
    assert lease["status"] == "reserved"
    assert lease["owner"]["id"] == member_id
    assert client.get("/api/branch-leases").json()[0]["id"] == lease["id"]

    confirmed = client.post(
        f"/api/branch-leases/{lease['id']}/confirm",
        json={
            "confirmation_key": "confirm-picker",
            "environment_key": "t3-environment-1",
            "base_commit": "a" * 40,
            "head_commit": "b" * 40,
            "ahead_count": 1,
            "behind_count": 0,
            "clean": True,
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "active"

    running = {
        "environment_key": "t3-environment-1",
        "base_commit": "a" * 40,
        "head_commit": "b" * 40,
        "ahead_count": 1,
        "behind_count": 0,
        "clean": True,
        "run_active": True,
        "remote_exists": True,
    }
    assert (
        client.post(
            f"/api/branch-leases/{lease['id']}/evidence",
            json={**running, "event_key": "branch-run-active"},
        ).status_code
        == 200
    )
    blocked_move = client.post(
        f"/api/branch-leases/{lease['id']}/move-request",
        json={
            "request_key": "move-while-running",
            "branch": "codex/blocked-move",
        },
    )
    assert blocked_move.status_code == 409
    assert (
        client.post(
            f"/api/branch-leases/{lease['id']}/evidence",
            json={
                **running,
                "event_key": "branch-run-stopped",
                "run_active": False,
            },
        ).status_code
        == 200
    )

    move = client.post(
        f"/api/branch-leases/{lease['id']}/move-request",
        json={
            "request_key": "move-picker-v2",
            "branch": "codex/branch-picker-v2",
        },
    )
    assert move.status_code == 200, move.text
    assert move.json()["pending_branch"] == "codex/branch-picker-v2"
    approved = client.post(
        f"/api/branch-leases/{lease['id']}/move-decision",
        json={"request_key": "move-picker-v2", "approved": True},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["move_approved_by_id"] == member_id
    moved = client.post(
        f"/api/branch-leases/{lease['id']}/move-confirmation",
        json={
            "confirmation_key": "move-confirm-picker-v2",
            "environment_key": "t3-environment-1",
            "base_commit": "a" * 40,
            "head_commit": "c" * 40,
            "ahead_count": 2,
            "behind_count": 0,
            "clean": True,
        },
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["branch"] == "codex/branch-picker-v2"
    assert moved.json()["pending_branch"] is None


def test_closed_branch_name_can_be_reserved_again():
    workspace = setup_coordinator()
    with Session(engine) as db:
        member = db.exec(
            select(Member).where(Member.id == workspace.member["id"])
        ).one()
        db.add(
            prompt_lease(
                db,
                member,
                "codex/APP-1-login",
                status="merged",
            )
        )
        db.commit()

    with Session(engine) as db:
        member = db.exec(
            select(Member).where(Member.id == workspace.member["id"])
        ).one()
        db.add(prompt_lease(db, member, "codex/APP-1-login"))
        db.commit()
