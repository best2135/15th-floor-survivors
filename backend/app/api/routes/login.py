from fastapi import APIRouter, HTTPException, Request, Response
from sqlmodel import select

from backend.app.api.deps import Db
from backend.app.core.config import settings
from backend.app.core.security import (
    digest,
    dummy_hash,
    passwords,
    sign_in,
    throttle_login,
)
from backend.app.models import (
    Credentials,
    LoginSession,
    Member,
    PublicMember,
    public_member,
)

router = APIRouter(tags=["login"])


@router.post("/api/login", response_model=PublicMember)
def login(data: Credentials, response: Response, db: Db):
    throttle_login(db, str(data.email).lower())
    member = db.exec(
        select(Member).where(Member.email == str(data.email).lower())
    ).first()
    valid = passwords.verify(
        data.password, member.password_hash if member else dummy_hash
    )
    if not valid or member is None:
        raise HTTPException(401, "Email or password is incorrect.")
    sign_in(db, member, response)
    return public_member(member)


@router.post("/api/logout", status_code=204)
def logout(request: Request, response: Response, db: Db):
    session = db.get(
        LoginSession, digest(request.cookies.get("workspace_session", ""))
    )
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
