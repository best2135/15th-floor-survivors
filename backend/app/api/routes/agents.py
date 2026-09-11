import secrets
from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, HTTPException
from sqlalchemy import text
from sqlmodel import col, select

from backend.app.api.deps import CurrentAgent, CurrentMember, Db
from backend.app.core.security import digest
from backend.app.models import (
    ActivityInput,
    AgentCredential,
    AgentCredentialIssued,
    AgentIdentity,
    Member,
    SessionInput,
    SessionReport,
    WorkSession,
    Workspace,
    now,
    public_member,
)

router = APIRouter(tags=["agents"])


@router.post(
    "/api/agent-credentials",
    status_code=201,
    response_model=AgentCredentialIssued,
)
def issue_agent_credential(member: CurrentMember, db: Db):
    db.exec(
        select(Member).where(Member.id == member.id).with_for_update()
    ).one()
    for old in db.exec(
        select(AgentCredential).where(AgentCredential.member_id == member.id)
    ):
        old.revoked = True
        db.add(old)
    token = secrets.token_urlsafe(32)
    credential = AgentCredential(
        member_id=member.id,
        token_hash=digest(token),
        expires_at=now() + timedelta(days=30),
    )
    db.add(credential)
    db.commit()
    return {"token": token, "expires_at": credential.expires_at}


@router.delete("/api/agent-credentials", status_code=204)
def revoke_agent_credentials(member: CurrentMember, db: Db):
    db.exec(
        select(Member).where(Member.id == member.id).with_for_update()
    ).one()
    for credential in db.exec(
        select(AgentCredential).where(AgentCredential.member_id == member.id)
    ):
        credential.revoked = True
        db.add(credential)
    db.commit()


@router.get("/api/agent/identity", response_model=AgentIdentity)
def agent_identity(credential: CurrentAgent, db: Db):
    member = db.get(Member, credential.member_id)
    if member is None:
        raise HTTPException(401, "Member is unavailable.")
    workspace = db.get(Workspace, member.workspace_id)
    return {
        "member": public_member(member),
        "workspace": {"name": workspace.name if workspace else ""},
    }


def session_report(session: WorkSession, credential: AgentCredential) -> dict:
    recent = (
        session.last_reported_at > now() - timedelta(minutes=5)
        and not credential.revoked
        and credential.expires_at > now()
        and not session.superseded
    )
    return {
        "id": str(session.id),
        "member_id": str(session.member_id),
        "label": session.label,
        "summary": session.summary,
        "last_reported_at": session.last_reported_at,
        "freshness": "recent" if recent else "unknown",
    }


@router.post("/api/agent/work-sessions", response_model=SessionReport)
def start_session(data: SessionInput, credential: CurrentAgent, db: Db):
    db.connection().execute(
        text("SELECT pg_advisory_xact_lock(:key)"),
        {"key": data.id.int % (2**63 - 1)},
    )
    session = db.exec(
        select(WorkSession).where(WorkSession.id == data.id).with_for_update()
    ).first()
    if session and session.credential_id != credential.id:
        raise HTTPException(403, "This session belongs to another connection.")
    if session and session.superseded:
        raise HTTPException(409, "This work session has been superseded.")
    if session is None:
        session = WorkSession(
            id=data.id,
            member_id=credential.member_id,
            credential_id=credential.id,
            label=data.label,
        )
        db.add(session)
        db.commit()
    return session_report(session, credential)


@router.post(
    "/api/agent/work-sessions/{session_id}/activity",
    response_model=SessionReport,
)
def report_activity(
    session_id: UUID, data: ActivityInput, credential: CurrentAgent, db: Db
):
    session = db.exec(
        select(WorkSession)
        .where(WorkSession.id == session_id)
        .with_for_update()
    ).first()
    if session is None or session.credential_id != credential.id:
        raise HTTPException(404, "Work session not found for this connection.")
    if session.superseded:
        raise HTTPException(409, "This work session has been superseded.")
    session.summary = data.summary.strip()
    session.last_reported_at = now()
    db.add(session)
    db.commit()
    return session_report(session, credential)


@router.get("/api/work-sessions", response_model=list[SessionReport])
def work_sessions(member: CurrentMember, db: Db):
    records = db.exec(
        select(WorkSession, AgentCredential)
        .join(
            AgentCredential,
            col(WorkSession.credential_id) == col(AgentCredential.id),
        )
        .join(Member, col(WorkSession.member_id) == col(Member.id))
        .where(Member.workspace_id == member.workspace_id)
        .distinct(col(WorkSession.member_id))
        .order_by(
            col(WorkSession.member_id),
            col(WorkSession.last_reported_at).desc(),
        )
    ).all()
    return [
        session_report(session, credential) for session, credential in records
    ]
