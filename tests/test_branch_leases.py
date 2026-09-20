from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from backend.app.core.db import engine
from backend.app.models import (
    BranchLease,
    CollaborationSession,
    Member,
    PromptRequest,
)
from tests.scenarios import setup_coordinator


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
