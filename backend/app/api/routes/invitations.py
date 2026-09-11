import secrets
from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from sqlmodel import col, select

from backend.app.api.deps import CurrentMember, Db
from backend.app.core.security import (
    digest,
    passwords,
    sign_in,
)
from backend.app.models import (
    Invitation,
    InviteInput,
    JoinInput,
    Member,
    PublicMember,
    Workspace,
    now,
    public_member,
)

router = APIRouter(tags=["invitations"])


@router.post("/api/invitations", status_code=201)
def invite(data: InviteInput, member: CurrentMember, db: Db):
    if member.role != "coordinator":
        raise HTTPException(403, "Only the coordinator can invite members.")
    db.exec(
        select(Workspace)
        .where(Workspace.id == member.workspace_id)
        .with_for_update()
    ).one()
    email = str(data.email).lower()
    members = db.exec(
        select(Member).where(Member.workspace_id == member.workspace_id)
    ).all()
    pending = db.exec(
        select(Invitation).where(
            Invitation.workspace_id == member.workspace_id,
            col(Invitation.used).is_(False),
            col(Invitation.expires_at) > now(),
        )
    ).all()
    if any(m.email == email for m in members) or any(
        i.email == email for i in pending
    ):
        raise HTTPException(
            409, "This person has already joined or has an active invitation."
        )
    if len(members) + len(pending) >= 3:
        raise HTTPException(
            409,
            "All seats are filled or reserved. Revoke an invitation first.",
        )
    token = secrets.token_urlsafe(32)
    invitation = Invitation(
        email=email,
        token_hash=digest(token),
        expires_at=now() + timedelta(days=2),
    )
    db.add(invitation)
    db.commit()
    return {
        "id": str(invitation.id),
        "email": email,
        "token": token,
        "expires_at": invitation.expires_at,
    }


@router.post("/api/join", status_code=201, response_model=PublicMember)
def join(data: JoinInput, response: Response, db: Db):
    db.exec(
        select(Workspace).where(Workspace.id == 1).with_for_update()
    ).first()
    invitation = db.exec(
        select(Invitation)
        .where(
            Invitation.token_hash == digest(data.token),
            col(Invitation.used).is_(False),
            col(Invitation.expires_at) > now(),
        )
        .with_for_update()
    ).first()
    if invitation is None:
        raise HTTPException(
            400, "This invitation is invalid, expired, or already used."
        )
    invitation.used = True
    member = Member(
        name=data.name,
        email=invitation.email,
        password_hash=passwords.hash(data.password),
    )
    db.add(member)
    db.add(invitation)
    db.flush()
    sign_in(db, member, response)
    return public_member(member)


@router.get("/api/invitations")
def invitations(member: CurrentMember, db: Db):
    if member.role != "coordinator":
        raise HTTPException(
            403, "Only the coordinator can manage invitations."
        )
    return [
        {"id": str(i.id), "email": i.email, "expires_at": i.expires_at}
        for i in db.exec(
            select(Invitation).where(
                Invitation.workspace_id == member.workspace_id,
                col(Invitation.used).is_(False),
                col(Invitation.expires_at) > now(),
            )
        )
    ]


@router.delete("/api/invitations/{invitation_id}", status_code=204)
def revoke(invitation_id: UUID, member: CurrentMember, db: Db):
    if member.role != "coordinator":
        raise HTTPException(
            403, "Only the coordinator can manage invitations."
        )
    db.exec(
        select(Workspace)
        .where(Workspace.id == member.workspace_id)
        .with_for_update()
    ).one()
    invitation = db.get(Invitation, invitation_id)
    if invitation is None or invitation.workspace_id != member.workspace_id:
        raise HTTPException(404, "Invitation not found.")
    invitation.used = True
    db.add(invitation)
    db.commit()
