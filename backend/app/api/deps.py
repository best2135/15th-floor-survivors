from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlmodel import Session, col, select

from backend.app.core.db import get_db
from backend.app.core.security import digest
from backend.app.models import (
    AgentCredential,
    LocalEnvironment,
    LoginSession,
    Member,
    now,
)

Db = Annotated[Session, Depends(get_db)]


def current_member(request: Request, db: Db) -> Member:
    token = request.cookies.get("workspace_session", "")
    session = db.get(LoginSession, digest(token))
    if session is None or session.expires_at <= now():
        raise HTTPException(401, "Sign in to your workspace.")
    member = db.get(Member, session.member_id)
    if member is None:
        raise HTTPException(401, "Sign in to your workspace.")
    return member


def current_agent(request: Request, db: Db) -> AgentCredential:
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not 32 <= len(token) <= 128:
        raise HTTPException(401, "Connect your Codex client again.")
    credential = db.exec(
        select(AgentCredential)
        .where(
            AgentCredential.token_hash == digest(token),
            col(AgentCredential.revoked).is_(False),
            col(AgentCredential.expires_at) > now(),
        )
        .with_for_update()
    ).first()
    if credential is None:
        raise HTTPException(401, "Connect your Codex client again.")
    return credential


CurrentMember = Annotated[Member, Depends(current_member)]
CurrentAgent = Annotated[AgentCredential, Depends(current_agent)]


def current_environment(request: Request, db: Db) -> LocalEnvironment:
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not 32 <= len(token) <= 128:
        raise HTTPException(401, "Pair this local environment again.")
    environment = db.exec(
        select(LocalEnvironment)
        .where(
            LocalEnvironment.token_hash == digest(token),
            col(LocalEnvironment.revoked).is_(False),
        )
        .with_for_update()
    ).first()
    if environment is None:
        raise HTTPException(401, "Pair this local environment again.")
    return environment


CurrentEnvironment = Annotated[LocalEnvironment, Depends(current_environment)]


def current_coordinator(member: CurrentMember) -> Member:
    if member.role != "coordinator":
        raise HTTPException(403, "Coordinator access required.")
    return member


Coordinator = Annotated[Member, Depends(current_coordinator)]
