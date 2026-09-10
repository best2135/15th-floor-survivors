import hashlib
import secrets
from datetime import timedelta
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pwdlib import PasswordHash
from pydantic import EmailStr, StringConstraints
from sqlalchemy import text
from sqlmodel import Field, Session, SQLModel, col, select
from sqlmodel._compat import SQLModelConfig

from backend.db import (
    AuthAttempt,
    Invitation,
    LoginSession,
    Member,
    Workspace,
    get_db,
    now,
    settings,
)

app = FastAPI(title="Team workspace")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type", "X-Requested-With"],
)
passwords = PasswordHash.recommended()
dummy_hash = passwords.hash(secrets.token_urlsafe(32))
Db = Annotated[Session, Depends(get_db)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


@app.middleware("http")
async def protect_requests(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"} and (
        request.headers.get("X-Requested-With") != "workspace"
        or (
            request.headers.get("origin")
            and request.headers["origin"] not in settings.allowed_origins
        )
    ):
        return JSONResponse({"detail": "Request origin not allowed."}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


class Credentials(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)


class Setup(Credentials):
    setup_key: str = Field(min_length=32, max_length=256)
    workspace_name: Name
    name: Name


class PublicMember(SQLModel):
    id: str
    name: str
    email: str
    role: str


def public_member(member: Member) -> PublicMember:
    return PublicMember(id=str(member.id), name=member.name, email=member.email, role=member.role)


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def sign_in(db: Session, member: Member, response: Response) -> None:
    token = secrets.token_urlsafe(32)
    db.add(
        LoginSession(
            token_hash=digest(token), member_id=member.id, expires_at=now() + timedelta(days=7)
        )
    )
    db.commit()
    response.set_cookie(
        "workspace_session",
        token,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="strict",
        max_age=7 * 86400,
        path="/",
    )


def current_member(request: Request, db: Db) -> Member:
    token = request.cookies.get("workspace_session", "")
    session = db.get(LoginSession, digest(token))
    if session is None or session.expires_at <= now():
        raise HTTPException(401, "Sign in to your workspace.")
    member = db.get(Member, session.member_id)
    if member is None:
        raise HTTPException(401, "Sign in to your workspace.")
    return member


CurrentMember = Annotated[Member, Depends(current_member)]


@app.get("/api/setup")
def setup_status(db: Db) -> dict:
    return {"required": db.get(Workspace, 1) is None}


@app.post("/api/setup", status_code=201, response_model=PublicMember)
def setup(data: Setup, response: Response, db: Db):
    key = settings.setup_key.get_secret_value()
    if len(key) < 32 or not secrets.compare_digest(data.setup_key.encode(), key.encode()):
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


@app.get("/api/workspace")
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


class InviteInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    email: EmailStr


class JoinInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    token: str = Field(min_length=32, max_length=128)
    name: Name
    password: str = Field(min_length=12, max_length=128)


@app.post("/api/invitations", status_code=201)
def invite(data: InviteInput, member: CurrentMember, db: Db):
    if member.role != "coordinator":
        raise HTTPException(403, "Only the coordinator can invite members.")
    db.exec(select(Workspace).where(Workspace.id == member.workspace_id).with_for_update()).one()
    email = str(data.email).lower()
    members = db.exec(select(Member).where(Member.workspace_id == member.workspace_id)).all()
    pending = db.exec(
        select(Invitation).where(
            Invitation.workspace_id == member.workspace_id,
            col(Invitation.used).is_(False),
            col(Invitation.expires_at) > now(),
        )
    ).all()
    if any(m.email == email for m in members) or any(i.email == email for i in pending):
        raise HTTPException(409, "This person has already joined or has an active invitation.")
    if len(members) + len(pending) >= 3:
        raise HTTPException(
            409, "All three seats are filled or reserved. Revoke an invitation first."
        )
    token = secrets.token_urlsafe(32)
    invitation = Invitation(
        email=email, token_hash=digest(token), expires_at=now() + timedelta(days=2)
    )
    db.add(invitation)
    db.commit()
    return {
        "id": str(invitation.id),
        "email": email,
        "token": token,
        "expires_at": invitation.expires_at,
    }


@app.post("/api/join", status_code=201, response_model=PublicMember)
def join(data: JoinInput, response: Response, db: Db):
    db.exec(select(Workspace).where(Workspace.id == 1).with_for_update()).first()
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
        raise HTTPException(400, "This invitation is invalid, expired, or already used.")
    invitation.used = True
    member = Member(
        name=data.name, email=invitation.email, password_hash=passwords.hash(data.password)
    )
    db.add(member)
    db.add(invitation)
    db.flush()
    sign_in(db, member, response)
    return public_member(member)


@app.post("/api/login", response_model=PublicMember)
def login(data: Credentials, response: Response, db: Db):
    throttle_login(db, str(data.email).lower())
    member = db.exec(select(Member).where(Member.email == str(data.email).lower())).first()
    valid = passwords.verify(data.password, member.password_hash if member else dummy_hash)
    if not valid or member is None:
        raise HTTPException(401, "Email or password is incorrect.")
    sign_in(db, member, response)
    return public_member(member)


@app.post("/api/logout", status_code=204)
def logout(request: Request, response: Response, db: Db):
    session = db.get(LoginSession, digest(request.cookies.get("workspace_session", "")))
    if session:
        db.delete(session)
        db.commit()
    response.delete_cookie(
        "workspace_session",
        path="/",
        secure=settings.secure_cookies,
        httponly=True,
        samesite="strict",
    )


@app.get("/api/invitations")
def invitations(member: CurrentMember, db: Db):
    if member.role != "coordinator":
        raise HTTPException(403, "Only the coordinator can manage invitations.")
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


@app.delete("/api/invitations/{invitation_id}", status_code=204)
def revoke(invitation_id: UUID, member: CurrentMember, db: Db):
    if member.role != "coordinator":
        raise HTTPException(403, "Only the coordinator can manage invitations.")
    db.exec(select(Workspace).where(Workspace.id == member.workspace_id).with_for_update()).one()
    invitation = db.get(Invitation, invitation_id)
    if invitation is None or invitation.workspace_id != member.workspace_id:
        raise HTTPException(404, "Invitation not found.")
    invitation.used = True
    db.add(invitation)
    db.commit()


def throttle_login(db: Session, email: str) -> None:
    key = digest(email)
    db.connection().execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": int(key[:15], 16)})
    attempt = db.get(AuthAttempt, key)
    if attempt is None:
        attempt = AuthAttempt(key=key)
    if attempt.started_at < now() - timedelta(minutes=15):
        attempt.started_at, attempt.count = now(), 0
    if attempt.count >= 10:
        raise HTTPException(429, "Too many sign-in attempts. Try again in 15 minutes.")
    attempt.count += 1
    db.add(attempt)
    db.commit()
