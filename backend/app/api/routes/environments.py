import asyncio
import secrets
from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import (
    APIRouter,
    HTTPException,
    Response,
    WebSocket,
    WebSocketDisconnect,
)
from pydantic import ValidationError
from sqlalchemy import func
from sqlmodel import Session, col, select

from backend.app.api.deps import CurrentEnvironment, CurrentMember, Db
from backend.app.api.routes.sessions import append_event, session_record
from backend.app.core.db import engine
from backend.app.core.security import (
    decrypt_provider_secret,
    digest,
    encrypt_provider_secret,
)
from backend.app.models import (
    AgentPermissionRequest,
    EnvironmentCredentialIssued,
    EnvironmentHeartbeatInput,
    EnvironmentPairing,
    EnvironmentPairingIssued,
    EnvironmentPairInput,
    EnvironmentPermissionRequestInput,
    EnvironmentPromptEventInput,
    LocalEnvironment,
    LocalEnvironmentView,
    Member,
    PromptAttempt,
    PromptRequest,
    now,
    public_member,
)

router = APIRouter(tags=["environments"])

PROMPT_TRANSITIONS = {
    "starting": {"running", "failed", "interrupted"},
    "running": {
        "needs_input",
        "completed",
        "failed",
        "cancelled",
        "interrupted",
    },
    "needs_input": {"running", "cancelled", "interrupted"},
    "cancellation_requested": {
        "cancelled",
        "completed",
        "failed",
        "interrupted",
    },
}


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


def apply_heartbeat(
    db: Session,
    environment: LocalEnvironment,
    data: EnvironmentHeartbeatInput,
) -> None:
    environment.capabilities = data.capabilities
    environment.usage_sharing = data.usage_sharing
    environment.session_remaining = data.session_remaining
    environment.session_resets_at = data.session_resets_at
    environment.weekly_remaining = data.weekly_remaining
    environment.weekly_resets_at = data.weekly_resets_at
    environment.usage_checked_at = data.usage_checked_at
    environment.last_seen_at = now()
    db.add(environment)


def socket_environment(token: str) -> UUID | None:
    with Session(engine) as db:
        environment = db.exec(
            select(LocalEnvironment).where(
                LocalEnvironment.token_hash == digest(token),
                col(LocalEnvironment.revoked).is_(False),
            )
        ).first()
        return environment.id if environment else None


def claim_next_prompt(environment_id: UUID) -> dict | None:
    with Session(engine) as db:
        environment = db.get(LocalEnvironment, environment_id)
        if environment is None or environment.revoked:
            return None
        active = db.exec(
            select(PromptRequest.id).where(
                PromptRequest.target_member_id == environment.member_id,
                col(PromptRequest.status).in_(
                    [
                        "starting",
                        "running",
                        "needs_input",
                        "cancellation_requested",
                    ]
                ),
            )
        ).first()
        if active is not None:
            environment.last_seen_at = now()
            db.add(environment)
            db.commit()
            return None
        prompt = db.exec(
            select(PromptRequest)
            .where(
                PromptRequest.target_member_id == environment.member_id,
                PromptRequest.status == "approved",
            )
            .order_by(col(PromptRequest.created_at))
            .with_for_update(skip_locked=True)
        ).first()
        if prompt is None:
            environment.last_seen_at = now()
            db.add(environment)
            db.commit()
            return None
        record = session_record(
            db,
            prompt.session_id,
            environment.workspace_id,
            lock=True,
        )
        prompt.status = "starting"
        prompt.environment_id = environment.id
        prompt.updated_at = now()
        attempt_number = db.exec(
            select(func.max(PromptAttempt.number)).where(
                PromptAttempt.prompt_request_id == prompt.id
            )
        ).one()
        attempt = PromptAttempt(
            prompt_request_id=prompt.id,
            environment_id=environment.id,
            number=(attempt_number or 0) + 1,
        )
        db.add(attempt)
        db.flush()
        environment.last_seen_at = now()
        db.add(prompt)
        db.add(environment)
        append_event(
            db,
            record,
            event_key=f"prompt-{prompt.id}-starting",
            kind="prompt_status",
            body=f"{environment.label} accepted the approved prompt.",
            author_member_id=environment.member_id,
            data={
                "prompt_request_id": str(prompt.id),
                "status": "starting",
            },
        )
        db.commit()
        return {
            "type": "prompt",
            "prompt_request_id": str(prompt.id),
            "attempt_id": str(attempt.id),
            "prompt": prompt.prompt,
            "permission_mode": prompt.permission_mode,
        }


def record_prompt_event(
    environment_id: UUID,
    data: EnvironmentPromptEventInput,
) -> None:
    with Session(engine) as db:
        environment = db.get(LocalEnvironment, environment_id)
        attempt = db.get(PromptAttempt, data.attempt_id)
        prompt = db.exec(
            select(PromptRequest)
            .where(PromptRequest.id == data.prompt_request_id)
            .with_for_update()
        ).first()
        if (
            environment is None
            or environment.revoked
            or prompt is None
            or attempt is None
            or attempt.prompt_request_id != prompt.id
            or attempt.environment_id != environment.id
            or prompt.environment_id != environment.id
            or prompt.target_member_id != environment.member_id
        ):
            raise ValueError("Prompt request is unavailable.")
        if (
            prompt.status != data.status
            and data.status not in PROMPT_TRANSITIONS.get(prompt.status, set())
        ):
            raise ValueError("Prompt status transition is invalid.")
        record = session_record(
            db,
            prompt.session_id,
            environment.workspace_id,
            lock=True,
        )
        append_event(
            db,
            record,
            event_key=f"agent-{data.event_key}",
            kind="agent_message",
            body=data.body,
            author_member_id=environment.member_id,
            data={
                "prompt_request_id": str(prompt.id),
                "environment_id": str(environment.id),
                "status": data.status,
            },
        )
        append_event(
            db,
            record,
            event_key=f"status-{data.event_key}",
            kind="prompt_status",
            body=(
                f"{environment.label} reported "
                f"{data.status.replace('_', ' ')}."
            ),
            author_member_id=environment.member_id,
            data={
                "prompt_request_id": str(prompt.id),
                "status": data.status,
            },
        )
        prompt.status = data.status
        prompt.updated_at = now()
        attempt.status = data.status
        if data.status in {"completed", "failed", "cancelled", "interrupted"}:
            attempt.completed_at = now()
        environment.last_seen_at = now()
        db.add(prompt)
        db.add(attempt)
        db.add(environment)
        db.commit()


def record_permission_request(
    environment_id: UUID,
    data: EnvironmentPermissionRequestInput,
) -> None:
    with Session(engine) as db:
        environment = db.get(LocalEnvironment, environment_id)
        attempt = db.get(PromptAttempt, data.attempt_id)
        prompt = db.get(PromptRequest, data.prompt_request_id)
        if (
            environment is None
            or environment.revoked
            or attempt is None
            or prompt is None
            or attempt.prompt_request_id != prompt.id
            or attempt.environment_id != environment.id
            or prompt.environment_id != environment.id
            or prompt.status not in {"starting", "running", "needs_input"}
        ):
            raise ValueError("Prompt request is unavailable.")
        existing = db.exec(
            select(AgentPermissionRequest).where(
                AgentPermissionRequest.prompt_attempt_id == attempt.id,
                AgentPermissionRequest.request_key == data.request_key,
            )
        ).first()
        if existing is not None:
            if existing.kind != data.kind or existing.summary != data.summary:
                raise ValueError("Permission request key has other content.")
            return
        record = session_record(
            db,
            prompt.session_id,
            environment.workspace_id,
            lock=True,
        )
        request = AgentPermissionRequest(
            prompt_attempt_id=attempt.id,
            environment_id=environment.id,
            request_key=data.request_key,
            kind=data.kind,
            summary=data.summary,
        )
        prompt.status = "needs_input"
        prompt.updated_at = now()
        attempt.status = "needs_input"
        db.add(request)
        db.add(prompt)
        db.add(attempt)
        db.flush()
        append_event(
            db,
            record,
            event_key=f"permission-{data.event_key}",
            kind="permission_request",
            body=data.summary,
            author_member_id=environment.member_id,
            data={
                "permission_request_id": str(request.id),
                "prompt_request_id": str(prompt.id),
                "kind": request.kind,
            },
        )
        db.commit()


def next_permission_decision(environment_id: UUID) -> dict | None:
    with Session(engine) as db:
        request = db.exec(
            select(AgentPermissionRequest)
            .where(
                AgentPermissionRequest.environment_id == environment_id,
                col(AgentPermissionRequest.status).in_(
                    ["approved", "declined"]
                ),
                col(AgentPermissionRequest.delivered_at).is_(None),
            )
            .order_by(col(AgentPermissionRequest.resolved_at))
            .with_for_update(skip_locked=True)
        ).first()
        if request is None:
            return None
        request.delivered_at = now()
        db.add(request)
        db.commit()
        return {
            "type": "permission_decision",
            "request_key": request.request_key,
            "decision": "accept"
            if request.status == "approved"
            else "decline",
        }


def next_cancellation(environment_id: UUID) -> dict | None:
    with Session(engine) as db:
        prompt = db.exec(
            select(PromptRequest)
            .where(
                PromptRequest.environment_id == environment_id,
                PromptRequest.status == "cancellation_requested",
                col(PromptRequest.cancellation_delivered_at).is_(None),
            )
            .order_by(col(PromptRequest.cancellation_requested_at))
            .with_for_update(skip_locked=True)
        ).first()
        if prompt is None:
            return None
        attempt = db.exec(
            select(PromptAttempt)
            .where(PromptAttempt.prompt_request_id == prompt.id)
            .order_by(col(PromptAttempt.number).desc())
        ).first()
        if attempt is None:
            return None
        prompt.cancellation_delivered_at = now()
        db.add(prompt)
        db.commit()
        return {
            "type": "cancel_prompt",
            "prompt_request_id": str(prompt.id),
            "attempt_id": str(attempt.id),
        }


def interrupt_environment(environment_id: UUID) -> None:
    with Session(engine) as db:
        environment = db.get(LocalEnvironment, environment_id)
        if environment is None:
            return
        prompts = db.exec(
            select(PromptRequest).where(
                PromptRequest.environment_id == environment.id,
                col(PromptRequest.status).in_(
                    [
                        "starting",
                        "running",
                        "needs_input",
                        "cancellation_requested",
                    ]
                ),
            )
        ).all()
        for prompt in prompts:
            attempt = db.exec(
                select(PromptAttempt)
                .where(
                    PromptAttempt.prompt_request_id == prompt.id,
                    PromptAttempt.environment_id == environment.id,
                )
                .order_by(col(PromptAttempt.number).desc())
            ).first()
            record = session_record(
                db,
                prompt.session_id,
                environment.workspace_id,
                lock=True,
            )
            cancelled = prompt.status == "cancellation_requested"
            prompt.status = "cancelled" if cancelled else "interrupted"
            prompt.updated_at = now()
            db.add(prompt)
            if attempt is not None:
                attempt.status = "cancelled" if cancelled else "interrupted"
                attempt.completed_at = now()
                db.add(attempt)
                permissions = db.exec(
                    select(AgentPermissionRequest).where(
                        AgentPermissionRequest.prompt_attempt_id == attempt.id,
                        AgentPermissionRequest.status == "waiting",
                    )
                ).all()
                for permission in permissions:
                    permission.status = "declined"
                    permission.resolved_at = now()
                    permission.delivered_at = now()
                    db.add(permission)
            append_event(
                db,
                record,
                event_key=f"disconnect-{uuid4().hex}",
                kind="prompt_status",
                body=f"{environment.label} disconnected during execution.",
                author_member_id=environment.member_id,
                data={
                    "prompt_request_id": str(prompt.id),
                    "status": prompt.status,
                },
            )
        db.commit()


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
    apply_heartbeat(db, environment, data)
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


@router.websocket("/api/agent-environments/connect")
async def connect_environment(websocket: WebSocket):
    scheme, _, token = websocket.headers.get("authorization", "").partition(
        " "
    )
    environment_id = (
        await asyncio.to_thread(socket_environment, token)
        if scheme.lower() == "bearer" and 32 <= len(token) <= 128
        else None
    )
    if environment_id is None:
        await websocket.close(code=4401)
        return
    await websocket.accept()
    try:
        while True:
            cancellation = await asyncio.to_thread(
                next_cancellation,
                environment_id,
            )
            if cancellation is not None:
                await websocket.send_json(cancellation)
            decision = await asyncio.to_thread(
                next_permission_decision,
                environment_id,
            )
            if decision is not None:
                await websocket.send_json(decision)
            command = await asyncio.to_thread(
                claim_next_prompt, environment_id
            )
            if command is not None:
                await websocket.send_json(command)
            try:
                message = await asyncio.wait_for(
                    websocket.receive_json(),
                    timeout=5,
                )
            except TimeoutError:
                continue
            if not isinstance(message, dict):
                await websocket.send_json(
                    {"type": "error", "detail": "Invalid environment event."}
                )
                continue
            try:
                if message.get("type") == "heartbeat":
                    heartbeat = EnvironmentHeartbeatInput.model_validate(
                        message.get("data", {})
                    )

                    def save_heartbeat() -> None:
                        with Session(engine) as db:
                            environment = db.get(
                                LocalEnvironment,
                                environment_id,
                            )
                            if environment is None or environment.revoked:
                                raise ValueError("Environment is unavailable.")
                            apply_heartbeat(db, environment, heartbeat)
                            db.commit()

                    await asyncio.to_thread(save_heartbeat)
                elif message.get("type") == "prompt_event":
                    event = EnvironmentPromptEventInput.model_validate(
                        message.get("data", {})
                    )
                    await asyncio.to_thread(
                        record_prompt_event,
                        environment_id,
                        event,
                    )
                elif message.get("type") == "permission_request":
                    permission = (
                        EnvironmentPermissionRequestInput.model_validate(
                            message.get("data", {})
                        )
                    )
                    await asyncio.to_thread(
                        record_permission_request,
                        environment_id,
                        permission,
                    )
                else:
                    raise ValueError("Unsupported environment event.")
                await websocket.send_json({"type": "ack"})
            except (ValidationError, ValueError):
                await websocket.send_json(
                    {"type": "error", "detail": "Environment event rejected."}
                )
    except WebSocketDisconnect:
        pass
    finally:
        await asyncio.to_thread(interrupt_environment, environment_id)
