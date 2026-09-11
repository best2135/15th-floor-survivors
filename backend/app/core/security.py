import hashlib
import secrets
from datetime import timedelta

from fastapi import HTTPException, Response
from pwdlib import PasswordHash
from sqlalchemy import text
from sqlmodel import Session

from backend.app.core.config import settings
from backend.app.models import AuthAttempt, LoginSession, Member, now

passwords = PasswordHash.recommended()
dummy_hash = passwords.hash(secrets.token_urlsafe(32))


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def sign_in(db: Session, member: Member, response: Response) -> None:
    token = secrets.token_urlsafe(32)
    db.add(
        LoginSession(
            token_hash=digest(token),
            member_id=member.id,
            expires_at=now() + timedelta(days=7),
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


def throttle_login(db: Session, email: str) -> None:
    key = digest(email)
    db.connection().execute(
        text("SELECT pg_advisory_xact_lock(:key)"), {"key": int(key[:15], 16)}
    )
    attempt = db.get(AuthAttempt, key)
    if attempt is None:
        attempt = AuthAttempt(key=key)
    if attempt.started_at < now() - timedelta(minutes=15):
        attempt.started_at, attempt.count = now(), 0
    if attempt.count >= 10:
        raise HTTPException(
            429, "Too many sign-in attempts. Try again in 15 minutes."
        )
    attempt.count += 1
    db.add(attempt)
    db.commit()
