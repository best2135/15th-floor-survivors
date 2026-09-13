import secrets
from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from sqlmodel import Session, col, select

from backend.app.api.deps import CurrentEnvironment, CurrentMember, Db
from backend.app.core.security import (
    decrypt_provider_secret,
    digest,
    encrypt_provider_secret,
)
from backend.app.models import (
    EnvironmentCredentialIssued,
    EnvironmentHeartbeatInput,
    EnvironmentPairing,
    EnvironmentPairingIssued,
    EnvironmentPairInput,
    LocalEnvironment,
    LocalEnvironmentView,
    Member,
    now,
    public_member,
)

router = APIRouter(tags=["environments"])


def environment_view(db: Session, environment: LocalEnvironment) -> dict:
    member = db.get(Member, environment.member_id)
    if member is None:
        raise HTTPException(409, "Environment owner is unavailable.")
    current = now()
    connected = environment.last_seen_at > current - timedelta(minutes=2)
    if not environment.usage_sharing:
        usage_state = "private"
    elif environment.usage_checked_at is None or (
        environment.session_remaining is None
        and environment.weekly_remaining is None
    ):
        usage_state = "unknown"
    elif environment.usage_checked_at < current - timedelta(minutes=10):
        usage_state = "stale"
    else:
        remaining = [
            value
            for value in (
                environment.session_remaining,
                environment.weekly_remaining,
            )
            if value is not None
        ]
        lowest = min(remaining)
        usage_state = (
            "exhausted"
            if lowest <= 0
            else "low"
            if lowest < 20
            else "available"
        )
    return {
        "id": environment.id,
        "member": public_member(member),
        "label": environment.label,
        "platform": environment.platform,
        "connection": "connected" if connected else "offline",
        "capabilities": environment.capabilities,
        "usage_state": usage_state,
        "session_remaining": (
            environment.session_remaining
            if environment.usage_sharing
            else None
        ),
        "session_resets_at": (
            environment.session_resets_at
            if environment.usage_sharing
            else None
        ),
        "weekly_remaining": (
            environment.weekly_remaining if environment.usage_sharing else None
        ),
        "weekly_resets_at": (
            environment.weekly_resets_at if environment.usage_sharing else None
        ),
        "usage_checked_at": (
            environment.usage_checked_at if environment.usage_sharing else None
        ),
        "last_seen_at": environment.last_seen_at,
    }


@router.post(
    "/api/environments/pairing-codes",
    response_model=EnvironmentPairingIssued,
    status_code=201,
)
def create_pairing_code(member: CurrentMember, db: Db):
    code = secrets.token_urlsafe(18)
    pairing = EnvironmentPairing(
        workspace_id=member.workspace_id,
        member_id=member.id,
        code_hash=digest(code),
        expires_at=now() + timedelta(minutes=10),
    )
    db.add(pairing)
    db.commit()
    return {"code": code, "expires_at": pairing.expires_at}


@router.post(
    "/api/agent-environments/pair",
    response_model=EnvironmentCredentialIssued,
    status_code=201,
)
def pair_environment(data: EnvironmentPairInput, response: Response, db: Db):
    pairing = db.exec(
        select(EnvironmentPairing)
        .where(EnvironmentPairing.code_hash == digest(data.code))
        .with_for_update()
    ).first()
    if pairing is None or pairing.expires_at <= now():
        raise HTTPException(401, "Pairing code is invalid or expired.")
    member = db.get(Member, pairing.member_id)
    if member is None:
        raise HTTPException(401, "Pairing code is invalid or expired.")
    if pairing.used_at is not None:
        environment = (
            db.get(LocalEnvironment, pairing.environment_id)
            if pairing.environment_id
            else None
        )
        if environment is None or environment.id != data.environment_id:
            raise HTTPException(409, "This pairing code was already used.")
        response.status_code = 200
        return {
            "environment_id": environment.id,
            "token": decrypt_provider_secret(environment.token_ciphertext),
            "member": public_member(member),
        }
    existing = db.get(LocalEnvironment, data.environment_id)
    if existing is not None and existing.member_id != member.id:
        raise HTTPException(
            409, "Environment identity belongs to another member."
        )
    token = secrets.token_urlsafe(32)
    environment = existing or LocalEnvironment(
        id=data.environment_id,
        workspace_id=pairing.workspace_id,
        member_id=member.id,
        token_hash=digest(token),
        token_ciphertext=encrypt_provider_secret(token),
        label=data.label,
        platform=data.platform,
    )
    environment.token_hash = digest(token)
    environment.token_ciphertext = encrypt_provider_secret(token)
    environment.label = data.label
    environment.platform = data.platform
    environment.revoked = False
    environment.last_seen_at = now()
    db.add(environment)
    db.flush()
    pairing.environment_id = environment.id
    pairing.used_at = now()
    db.add(pairing)
    db.commit()
    return {
        "environment_id": environment.id,
        "token": token,
        "member": public_member(member),
    }


@router.post(
    "/api/agent-environments/heartbeat",
    response_model=LocalEnvironmentView,
)
def heartbeat_environment(
    data: EnvironmentHeartbeatInput,
    environment: CurrentEnvironment,
    db: Db,
):
    environment.capabilities = data.capabilities
    environment.usage_sharing = data.usage_sharing
    environment.session_remaining = data.session_remaining
    environment.session_resets_at = data.session_resets_at
    environment.weekly_remaining = data.weekly_remaining
    environment.weekly_resets_at = data.weekly_resets_at
    environment.usage_checked_at = data.usage_checked_at
    environment.last_seen_at = now()
    db.add(environment)
    db.commit()
    db.refresh(environment)
    return environment_view(db, environment)


@router.get(
    "/api/environments",
    response_model=list[LocalEnvironmentView],
)
def list_environments(member: CurrentMember, db: Db):
    records = db.exec(
        select(LocalEnvironment)
        .where(
            LocalEnvironment.workspace_id == member.workspace_id,
            col(LocalEnvironment.revoked).is_(False),
        )
        .order_by(col(LocalEnvironment.last_seen_at).desc())
    ).all()
    return [environment_view(db, record) for record in records]


@router.delete("/api/environments/{environment_id}", status_code=204)
def revoke_environment(
    environment_id: UUID,
    member: CurrentMember,
    db: Db,
):
    environment = db.exec(
        select(LocalEnvironment)
        .where(
            LocalEnvironment.id == environment_id,
            LocalEnvironment.workspace_id == member.workspace_id,
        )
        .with_for_update()
    ).first()
    if environment is None or (
        environment.member_id != member.id and member.role != "coordinator"
    ):
        raise HTTPException(404, "Environment not found.")
    environment.revoked = True
    db.add(environment)
    db.commit()
