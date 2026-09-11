import secrets

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import text
from sqlmodel import col, select

from backend.app.api.deps import CurrentMember, Db
from backend.app.core.config import settings
from backend.app.core.security import (
    passwords,
    sign_in,
)
from backend.app.models import (
    Member,
    PublicMember,
    Setup,
    Workspace,
    public_member,
)

router = APIRouter(tags=["workspace"])


@router.get("/api/setup")
def setup_status(db: Db) -> dict:
    return {"required": db.get(Workspace, 1) is None}


@router.post("/api/setup", status_code=201, response_model=PublicMember)
def setup(data: Setup, response: Response, db: Db):
    key = settings.setup_key.get_secret_value()
    if len(key) < 32 or not secrets.compare_digest(
        data.setup_key.encode(), key.encode()
    ):
        raise HTTPException(403, "Invalid setup key.")
    db.connection().execute(text("SELECT pg_advisory_xact_lock(17001)"))
    if db.get(Workspace, 1):
        raise HTTPException(409, "This workspace is already initialized.")
    db.add(Workspace(name=data.workspace_name))
    db.flush()
    member = Member(
        name=data.name,
        email=str(data.email).lower(),
        password_hash=passwords.hash(data.password),
        role="coordinator",
    )
    db.add(member)
    db.flush()
    sign_in(db, member, response)
    return public_member(member)


@router.get("/api/workspace")
def overview(member: CurrentMember, db: Db):
    workspace = db.get(Workspace, member.workspace_id)
    if workspace is None:
        raise HTTPException(404, "Workspace not found.")
    return {
        "name": workspace.name,
        "current_member": public_member(member),
        "members": [
            public_member(m)
            for m in db.exec(
                select(Member)
                .where(Member.workspace_id == member.workspace_id)
                .order_by(col(Member.joined_at))
            )
        ],
    }
