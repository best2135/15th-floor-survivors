import re
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import func
from sqlmodel import Session, col, select

from backend.app.api.deps import Coordinator, CurrentMember, Db
from backend.app.branch_leases import (
    branch_lease_view,
    evidence_is_fresh,
    prompt_lease,
)
from backend.app.core.usage import usage_state
from backend.app.models import (
    AgentPermissionRequest,
    CollaborationSession,
    CollaborationSessionCreate,
    CollaborationSessionSummary,
    CollaborationSessionView,
    Idea,
    IdeaEdit,
    IdeaInput,
    IdeaStatusInput,
    IdeaView,
    LocalEnvironment,
    Member,
    PermissionDecisionInput,
    PermissionRequestView,
    PromptAttempt,
    PromptRequest,
    PromptRequestInput,
    PromptRequestView,
    SessionEvent,
    SessionEventView,
    SessionMessageInput,
    SessionParticipant,
    SessionPromotion,
    SessionPromotionInput,
    T3PromptEventInput,
    T3PromptStartInput,
    T3PromptStartView,
    Workspace,
    now,
    public_member,
)

router = APIRouter(tags=["sessions"])

SHARED_CHANGE = re.compile(
    r"\b(api|contract|schema|migration|database|dependency|shared type)\b",
    re.IGNORECASE,
)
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


def session_record(
    db: Session,
    session_id: UUID,
    workspace_id: int,
    *,
    lock: bool = False,
) -> CollaborationSession:
    statement = select(CollaborationSession).where(
        CollaborationSession.id == session_id,
        CollaborationSession.workspace_id == workspace_id,
    )
    if lock:
        statement = statement.with_for_update()
    record = db.exec(statement).first()
    if record is None:
        raise HTTPException(404, "Session not found.")
    return record


def participant_ids(db: Session, session_id: UUID) -> list[UUID]:
    return list(
        db.exec(
            select(SessionParticipant.member_id).where(
                SessionParticipant.session_id == session_id
            )
        ).all()
    )


def require_participant(
    db: Session,
    session_id: UUID,
    member_id: UUID,
) -> None:
    if db.get(SessionParticipant, (session_id, member_id)) is None:
        raise HTTPException(403, "Join this session before contributing.")


def require_usage_capacity(db: Session, member_id: UUID) -> None:
    environment = db.exec(
        select(LocalEnvironment)
        .where(
            LocalEnvironment.member_id == member_id,
            col(LocalEnvironment.revoked).is_(False),
        )
        .order_by(col(LocalEnvironment.last_seen_at).desc())
    ).first()
    if environment is not None and usage_state(environment) == "exhausted":
        raise HTTPException(
            409,
            "This Codex environment has exhausted its reported usage limit.",
        )


def event_view(db: Session, event: SessionEvent) -> dict:
    author = (
        db.get(Member, event.author_member_id)
        if event.author_member_id
        else None
    )
    return {
        "id": event.id,
        "sequence": event.sequence,
        "event_key": event.event_key,
        "kind": event.kind,
        "author": public_member(author) if author else None,
        "body": event.body,
        "data": event.data,
        "created_at": event.created_at,
    }


def prompt_view(db: Session, prompt: PromptRequest) -> dict:
    requester = db.get(Member, prompt.requester_member_id)
    target = db.get(Member, prompt.target_member_id)
    if requester is None or target is None:
        raise HTTPException(409, "Prompt participants are unavailable.")
    attempts = db.exec(
        select(PromptAttempt)
        .where(PromptAttempt.prompt_request_id == prompt.id)
        .order_by(col(PromptAttempt.number))
    ).all()
    lease = prompt_lease(db, prompt.id)
    return {
        "id": prompt.id,
        "request_key": prompt.request_key,
        "requester": public_member(requester),
        "target": public_member(target),
        "prompt": prompt.prompt,
        "permission_mode": prompt.permission_mode,
        "status": prompt.status,
        "created_at": prompt.created_at,
        "decided_at": prompt.decided_at,
        "attempts": attempts,
        "branch_lease": branch_lease_view(db, lease) if lease else None,
    }


def idea_view(db: Session, idea: Idea) -> dict:
    author = db.get(Member, idea.author_member_id)
    if author is None:
        raise HTTPException(409, "Idea author is unavailable.")
    return {
        "id": idea.id,
        "author": public_member(author),
        "title": idea.title,
        "body": idea.body,
        "status": idea.status,
        "revision": idea.revision,
        "created_at": idea.created_at,
        "updated_at": idea.updated_at,
    }


def permission_view(db: Session, request: AgentPermissionRequest) -> dict:
    attempt = db.get(PromptAttempt, request.prompt_attempt_id)
    prompt = (
        db.get(PromptRequest, attempt.prompt_request_id) if attempt else None
    )
    owner = db.get(Member, prompt.target_member_id) if prompt else None
    if attempt is None or prompt is None or owner is None:
        raise HTTPException(409, "Permission request is incomplete.")
    return {
        "id": request.id,
        "prompt_request_id": prompt.id,
        "attempt_id": attempt.id,
        "owner": public_member(owner),
        "kind": request.kind,
        "summary": request.summary,
        "status": request.status,
        "created_at": request.created_at,
        "resolved_at": request.resolved_at,
    }


def promotion_view(db: Session, promotion: SessionPromotion) -> dict:
    member = db.get(Member, promotion.promoted_by_id)
    if member is None:
        raise HTTPException(409, "Promotion owner is unavailable.")
    return {
        "promoted_by": public_member(member),
        "event_ids": [UUID(item) for item in promotion.event_ids],
        "idea_ids": [UUID(item) for item in promotion.idea_ids],
        "context": promotion.context,
        "created_at": promotion.created_at,
    }


def session_warnings(
    record: CollaborationSession,
    prompts: list[PromptRequest],
) -> list[str]:
    if record.workflow != "prompt":
        return []
    warnings = []
    if len({prompt.target_member_id for prompt in prompts}) > 1:
        warnings.append("Work spans more than one agent owner.")
    write_prompts = [
        prompt
        for prompt in prompts
        if prompt.permission_mode == "workspace_write"
    ]
    if len(write_prompts) > 1:
        warnings.append(
            "Multiple write requests may need coordinated delivery."
        )
    if any(SHARED_CHANGE.search(prompt.prompt) for prompt in prompts):
        warnings.append(
            "The discussion may change a shared contract or dependency."
        )
    return warnings


def session_summary(db: Session, record: CollaborationSession) -> dict:
    creator = db.get(Member, record.created_by_id)
    if creator is None:
        raise HTTPException(409, "Session creator is unavailable.")
    last_event_at = db.exec(
        select(func.max(SessionEvent.created_at)).where(
            SessionEvent.session_id == record.id
        )
    ).one()
    return {
        "id": record.id,
        "title": record.title,
        "workflow": record.workflow,
        "permission_mode": record.permission_mode,
        "status": record.status,
        "created_by": public_member(creator),
        "participant_ids": participant_ids(db, record.id),
        "source_idea_id": record.source_idea_id,
        "source_idea_revision": record.source_idea_revision,
        "created_at": record.created_at,
        "last_event_at": last_event_at,
    }


def session_view(db: Session, record: CollaborationSession) -> dict:
    members = [
        db.get(Member, member_id)
        for member_id in participant_ids(db, record.id)
    ]
    events = db.exec(
        select(SessionEvent)
        .where(SessionEvent.session_id == record.id)
        .order_by(col(SessionEvent.sequence))
    ).all()
    prompts = db.exec(
        select(PromptRequest)
        .where(PromptRequest.session_id == record.id)
        .order_by(col(PromptRequest.created_at))
    ).all()
    permissions = db.exec(
        select(AgentPermissionRequest)
        .join(
            PromptAttempt,
            col(AgentPermissionRequest.prompt_attempt_id)
            == col(PromptAttempt.id),
        )
        .join(
            PromptRequest,
            col(PromptAttempt.prompt_request_id) == col(PromptRequest.id),
        )
        .where(PromptRequest.session_id == record.id)
        .order_by(col(AgentPermissionRequest.created_at))
    ).all()
    ideas = db.exec(
        select(Idea)
        .where(Idea.session_id == record.id)
        .order_by(col(Idea.created_at).desc())
    ).all()
    promotion = db.get(SessionPromotion, record.id)
    source_idea = (
        db.get(Idea, record.source_idea_id) if record.source_idea_id else None
    )
    return {
        "session": session_summary(db, record),
        "participants": [
            public_member(member) for member in members if member
        ],
        "events": [event_view(db, event) for event in events],
        "prompt_requests": [prompt_view(db, prompt) for prompt in prompts],
        "permission_requests": [
            permission_view(db, request) for request in permissions
        ],
        "ideas": [idea_view(db, idea) for idea in ideas],
        "source_idea": idea_view(db, source_idea) if source_idea else None,
        "promotion": promotion_view(db, promotion) if promotion else None,
        "warnings": session_warnings(record, list(prompts)),
    }


def append_event(
    db: Session,
    record: CollaborationSession,
    *,
    event_key: str,
    kind: str,
    body: str,
    author_member_id: UUID | None,
    data: dict[str, object] | None = None,
) -> tuple[SessionEvent, bool]:
    existing = db.exec(
        select(SessionEvent).where(
            SessionEvent.session_id == record.id,
            SessionEvent.event_key == event_key,
        )
    ).first()
    payload = data or {}
    if existing is not None:
        if (
            existing.kind != kind
            or existing.body != body
            or existing.author_member_id != author_member_id
            or existing.data != payload
        ):
            raise HTTPException(409, "This event key has other content.")
        return existing, False
    sequence = db.exec(
        select(func.max(SessionEvent.sequence)).where(
            SessionEvent.session_id == record.id
        )
    ).one()
    event = SessionEvent(
        session_id=record.id,
        sequence=(sequence or 0) + 1,
        event_key=event_key,
        kind=kind,
        author_member_id=author_member_id,
        body=body,
        data=payload,
    )
    db.add(event)
    db.flush()
    return event, True


@router.get(
    "/api/collaboration-sessions",
    response_model=list[CollaborationSessionSummary],
)
def list_sessions(member: CurrentMember, db: Db):
    records = db.exec(
        select(CollaborationSession)
        .where(CollaborationSession.workspace_id == member.workspace_id)
        .order_by(col(CollaborationSession.created_at).desc())
    ).all()
    return [session_summary(db, record) for record in records]


@router.post(
    "/api/collaboration-sessions",
    response_model=CollaborationSessionView,
    status_code=201,
)
def create_session(
    data: CollaborationSessionCreate,
    response: Response,
    member: CurrentMember,
    db: Db,
):
    db.exec(
        select(Workspace)
        .where(Workspace.id == member.workspace_id)
        .with_for_update()
    ).one()
    existing = db.exec(
        select(CollaborationSession).where(
            CollaborationSession.workspace_id == member.workspace_id,
            CollaborationSession.session_key == data.session_key,
        )
    ).first()
    if existing is not None:
        summary = session_summary(db, existing)
        if (
            existing.title != data.title
            or existing.workflow != data.workflow
            or existing.permission_mode != data.permission_mode
            or existing.source_idea_id != data.source_idea_id
            or set(summary["participant_ids"]) != set(data.participant_ids)
        ):
            raise HTTPException(409, "This session key has other content.")
        response.status_code = 200
        return session_view(db, existing)
    if member.id not in data.participant_ids:
        raise HTTPException(422, "The session creator must participate.")
    members = db.exec(
        select(Member).where(
            Member.workspace_id == member.workspace_id,
            col(Member.id).in_(data.participant_ids),
        )
    ).all()
    if {item.id for item in members} != set(data.participant_ids):
        raise HTTPException(
            422, "Every participant must be a workspace member."
        )
    source_idea = (
        db.get(Idea, data.source_idea_id) if data.source_idea_id else None
    )
    source_session = (
        db.get(CollaborationSession, source_idea.session_id)
        if source_idea
        else None
    )
    if data.source_idea_id is not None and (
        source_idea is None
        or source_session is None
        or source_session.workspace_id != member.workspace_id
        or source_idea.status != "accepted"
    ):
        raise HTTPException(422, "Choose an accepted idea in this workspace.")
    record = CollaborationSession(
        workspace_id=member.workspace_id,
        session_key=data.session_key,
        title=data.title,
        workflow=data.workflow,
        permission_mode=data.permission_mode,
        created_by_id=member.id,
        source_idea_id=source_idea.id if source_idea else None,
        source_idea_revision=source_idea.revision if source_idea else None,
    )
    db.add(record)
    db.flush()
    for participant_id in data.participant_ids:
        db.add(
            SessionParticipant(
                session_id=record.id,
                member_id=participant_id,
            )
        )
    append_event(
        db,
        record,
        event_key="session-created",
        kind="system",
        body=(
            f"{member.name} started this {data.workflow} session from "
            f"the accepted idea “{source_idea.title}”."
            if source_idea
            else f"{member.name} created this {data.workflow} session."
        ),
        author_member_id=member.id,
        data=(
            {
                "source_idea_id": str(source_idea.id),
                "source_idea_revision": source_idea.revision,
            }
            if source_idea
            else None
        ),
    )
    db.commit()
    db.refresh(record)
    return session_view(db, record)


@router.get(
    "/api/collaboration-sessions/{session_id}",
    response_model=CollaborationSessionView,
)
def get_session(session_id: UUID, member: CurrentMember, db: Db):
    return session_view(
        db,
        session_record(db, session_id, member.workspace_id),
    )


@router.post(
    "/api/collaboration-sessions/{session_id}/messages",
    response_model=SessionEventView,
    status_code=201,
)
def create_message(
    session_id: UUID,
    data: SessionMessageInput,
    response: Response,
    member: CurrentMember,
    db: Db,
):
    record = session_record(db, session_id, member.workspace_id, lock=True)
    require_participant(db, record.id, member.id)
    event, created = append_event(
        db,
        record,
        event_key=data.event_key,
        kind="message",
        body=data.body,
        author_member_id=member.id,
    )
    if not created:
        response.status_code = 200
    db.commit()
    db.refresh(event)
    return event_view(db, event)


@router.post(
    "/api/collaboration-sessions/{session_id}/prompt-requests",
    response_model=PromptRequestView,
    status_code=201,
)
def create_prompt_request(
    session_id: UUID,
    data: PromptRequestInput,
    response: Response,
    member: CurrentMember,
    db: Db,
):
    record = session_record(db, session_id, member.workspace_id, lock=True)
    require_participant(db, record.id, member.id)
    require_participant(db, record.id, data.target_member_id)
    if record.workflow != "prompt":
        raise HTTPException(409, "Agent prompts belong in a Prompt session.")
    existing = db.exec(
        select(PromptRequest).where(
            PromptRequest.session_id == record.id,
            PromptRequest.request_key == data.request_key,
        )
    ).first()
    if existing is not None:
        if (
            existing.requester_member_id != member.id
            or existing.target_member_id != data.target_member_id
            or existing.prompt != data.prompt
            or existing.permission_mode != data.permission_mode
        ):
            raise HTTPException(409, "This prompt key has other content.")
        response.status_code = 200
        return prompt_view(db, existing)
    require_usage_capacity(db, data.target_member_id)
    prompt = PromptRequest(
        session_id=record.id,
        request_key=data.request_key,
        requester_member_id=member.id,
        target_member_id=data.target_member_id,
        prompt=data.prompt,
        permission_mode=data.permission_mode,
    )
    db.add(prompt)
    db.flush()
    append_event(
        db,
        record,
        event_key=f"prompt-{data.request_key}",
        kind="prompt_request",
        body=data.prompt,
        author_member_id=member.id,
        data={
            "prompt_request_id": str(prompt.id),
            "target_member_id": str(data.target_member_id),
            "permission_mode": data.permission_mode,
        },
    )
    db.commit()
    db.refresh(prompt)
    return prompt_view(db, prompt)


def decide_prompt(
    db: Session,
    prompt_id: UUID,
    member: Member,
    status: str,
) -> PromptRequest:
    prompt = db.exec(
        select(PromptRequest)
        .where(PromptRequest.id == prompt_id)
        .with_for_update()
    ).first()
    if prompt is None or prompt.target_member_id != member.id:
        raise HTTPException(404, "Prompt request not found for this owner.")
    record = session_record(
        db, prompt.session_id, member.workspace_id, lock=True
    )
    if prompt.status == status:
        return prompt
    if prompt.status != "waiting_for_owner":
        raise HTTPException(409, "This prompt request is already decided.")
    if status == "approved":
        require_usage_capacity(db, member.id)
    prompt.status = status
    prompt.decided_at = now()
    db.add(prompt)
    append_event(
        db,
        record,
        event_key=f"prompt-{prompt.id}-{status}",
        kind="prompt_status",
        body=f"{member.name} {status} the prompt request.",
        author_member_id=member.id,
        data={"prompt_request_id": str(prompt.id), "status": status},
    )
    db.commit()
    db.refresh(prompt)
    return prompt


@router.post(
    "/api/prompt-requests/{prompt_id}/approve",
    response_model=PromptRequestView,
)
def approve_prompt(prompt_id: UUID, member: CurrentMember, db: Db):
    return prompt_view(db, decide_prompt(db, prompt_id, member, "approved"))


@router.post(
    "/api/prompt-requests/{prompt_id}/decline",
    response_model=PromptRequestView,
)
def decline_prompt(prompt_id: UUID, member: CurrentMember, db: Db):
    return prompt_view(db, decide_prompt(db, prompt_id, member, "declined"))


def t3_start_view(prompt: PromptRequest, attempt: PromptAttempt) -> dict:
    return {
        "prompt_request_id": prompt.id,
        "attempt_id": attempt.id,
        "prompt": prompt.prompt,
        "permission_mode": prompt.permission_mode,
        "status": attempt.status,
    }


@router.post(
    "/api/prompt-requests/{prompt_id}/t3-start",
    response_model=T3PromptStartView,
)
def start_t3_prompt(
    prompt_id: UUID,
    data: T3PromptStartInput,
    member: CurrentMember,
    db: Db,
):
    prompt = db.exec(
        select(PromptRequest)
        .where(PromptRequest.id == prompt_id)
        .with_for_update()
    ).first()
    if prompt is None or prompt.target_member_id != member.id:
        raise HTTPException(404, "Prompt request not found for this owner.")
    existing = db.exec(
        select(PromptAttempt).where(
            PromptAttempt.prompt_request_id == prompt.id,
            PromptAttempt.start_key == data.start_key,
        )
    ).first()
    if existing is not None:
        return t3_start_view(prompt, existing)
    if prompt.status != "approved":
        raise HTTPException(409, "Approve this prompt before T3 starts it.")
    if prompt.permission_mode == "workspace_write":
        lease = prompt_lease(db, prompt.id)
        if (
            lease is None
            or lease.owner_member_id != member.id
            or lease.status != "active"
            or not evidence_is_fresh(lease)
        ):
            raise HTTPException(
                409,
                "Confirm a fresh branch checkout before T3 starts this write.",
            )
        lease.run_active = True
        lease.updated_at = now()
        db.add(lease)
    require_usage_capacity(db, member.id)
    db.exec(
        select(Member).where(Member.id == member.id).with_for_update()
    ).one()
    active = db.exec(
        select(PromptRequest.id).where(
            PromptRequest.target_member_id == member.id,
            PromptRequest.id != prompt.id,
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
        raise HTTPException(
            409,
            "Finish this member's active request before starting another.",
        )
    record = session_record(
        db,
        prompt.session_id,
        member.workspace_id,
        lock=True,
    )
    next_number = db.exec(
        select(func.max(PromptAttempt.number)).where(
            PromptAttempt.prompt_request_id == prompt.id
        )
    ).one()
    attempt = PromptAttempt(
        prompt_request_id=prompt.id,
        number=(next_number or 0) + 1,
        backend="t3",
        start_key=data.start_key,
    )
    prompt.status = "starting"
    prompt.environment_id = None
    prompt.updated_at = now()
    db.add(prompt)
    db.add(attempt)
    db.flush()
    append_event(
        db,
        record,
        event_key=f"t3-start-{data.start_key}",
        kind="prompt_status",
        body=f"{member.name} routed the approved prompt to linked T3.",
        author_member_id=member.id,
        data={
            "prompt_request_id": str(prompt.id),
            "attempt_id": str(attempt.id),
            "status": "starting",
            "backend": "t3",
        },
    )
    db.commit()
    db.refresh(attempt)
    return t3_start_view(prompt, attempt)


@router.post(
    "/api/prompt-requests/{prompt_id}/t3-events",
    response_model=PromptRequestView,
)
def record_t3_prompt_event(
    prompt_id: UUID,
    data: T3PromptEventInput,
    member: CurrentMember,
    db: Db,
):
    prompt = db.exec(
        select(PromptRequest)
        .where(PromptRequest.id == prompt_id)
        .with_for_update()
    ).first()
    attempt = db.get(PromptAttempt, data.attempt_id)
    lease = prompt_lease(db, prompt.id) if prompt else None
    if (
        prompt is None
        or attempt is None
        or prompt.id != data.prompt_request_id
        or attempt.prompt_request_id != prompt.id
        or prompt.target_member_id != member.id
        or attempt.backend != "t3"
    ):
        raise HTTPException(404, "T3 prompt attempt not found for this owner.")
    if (
        prompt.status != data.status
        and data.status not in PROMPT_TRANSITIONS.get(prompt.status, set())
    ):
        raise HTTPException(409, "T3 prompt status transition is invalid.")
    if (
        attempt.external_turn_id
        and data.external_turn_id
        and attempt.external_turn_id != data.external_turn_id
    ):
        raise HTTPException(409, "This attempt belongs to another T3 turn.")
    record = session_record(
        db,
        prompt.session_id,
        member.workspace_id,
        lock=True,
    )
    append_event(
        db,
        record,
        event_key=f"t3-agent-{data.event_key}",
        kind="agent_message",
        body=data.body,
        author_member_id=member.id,
        data={
            "prompt_request_id": str(prompt.id),
            "attempt_id": str(attempt.id),
            "status": data.status,
            "backend": "t3",
            "changed_files": [
                item.model_dump() for item in data.changed_files
            ],
            "checkpoint_ref": data.checkpoint_ref,
            "external_turn_id": data.external_turn_id,
        },
    )
    prompt.status = data.status
    prompt.updated_at = now()
    attempt.status = data.status
    if data.external_turn_id:
        attempt.external_turn_id = data.external_turn_id
    if data.status in {"completed", "failed", "cancelled", "interrupted"}:
        attempt.completed_at = now()
        attempt.changed_files = [
            item.model_dump() for item in data.changed_files
        ]
        attempt.checkpoint_ref = data.checkpoint_ref
    if lease is not None:
        lease.run_active = data.status in {
            "starting",
            "running",
            "needs_input",
            "cancellation_requested",
        }
        lease.updated_at = now()
        db.add(lease)
    db.add(prompt)
    db.add(attempt)
    db.commit()
    db.refresh(prompt)
    return prompt_view(db, prompt)


@router.post(
    "/api/prompt-requests/{prompt_id}/retry",
    response_model=PromptRequestView,
)
def retry_prompt(prompt_id: UUID, member: CurrentMember, db: Db):
    prompt = db.exec(
        select(PromptRequest)
        .where(PromptRequest.id == prompt_id)
        .with_for_update()
    ).first()
    if prompt is None or prompt.target_member_id != member.id:
        raise HTTPException(404, "Prompt request not found for this owner.")
    if prompt.status not in {"failed", "cancelled", "interrupted"}:
        raise HTTPException(409, "Only a stopped prompt can be retried.")
    record = session_record(
        db, prompt.session_id, member.workspace_id, lock=True
    )
    next_number = db.exec(
        select(func.max(PromptAttempt.number)).where(
            PromptAttempt.prompt_request_id == prompt.id
        )
    ).one()
    prompt.status = "approved"
    prompt.environment_id = None
    prompt.cancellation_requested_at = None
    prompt.cancellation_delivered_at = None
    prompt.updated_at = now()
    db.add(prompt)
    append_event(
        db,
        record,
        event_key=f"prompt-{prompt.id}-retry-{(next_number or 0) + 1}",
        kind="prompt_status",
        body=f"{member.name} approved another attempt.",
        author_member_id=member.id,
        data={
            "prompt_request_id": str(prompt.id),
            "status": "approved",
        },
    )
    db.commit()
    db.refresh(prompt)
    return prompt_view(db, prompt)


@router.post(
    "/api/prompt-requests/{prompt_id}/cancel",
    response_model=PromptRequestView,
)
def cancel_prompt(prompt_id: UUID, member: CurrentMember, db: Db):
    prompt = db.exec(
        select(PromptRequest)
        .where(PromptRequest.id == prompt_id)
        .with_for_update()
    ).first()
    if prompt is None or prompt.target_member_id != member.id:
        raise HTTPException(404, "Prompt request not found for this owner.")
    if prompt.status == "cancelled":
        return prompt_view(db, prompt)
    if prompt.status not in {
        "approved",
        "starting",
        "running",
        "needs_input",
        "cancellation_requested",
    }:
        raise HTTPException(409, "This prompt cannot be cancelled.")
    record = session_record(
        db, prompt.session_id, member.workspace_id, lock=True
    )
    if prompt.status == "approved":
        prompt.status = "cancelled"
    else:
        prompt.status = "cancellation_requested"
        prompt.cancellation_requested_at = now()
    prompt.updated_at = now()
    db.add(prompt)
    append_event(
        db,
        record,
        event_key=f"prompt-{prompt.id}-cancel",
        kind="prompt_status",
        body=f"{member.name} requested cancellation.",
        author_member_id=member.id,
        data={
            "prompt_request_id": str(prompt.id),
            "status": prompt.status,
        },
    )
    db.commit()
    db.refresh(prompt)
    return prompt_view(db, prompt)


@router.post(
    "/api/collaboration-sessions/{session_id}/promote",
    response_model=CollaborationSessionView,
)
def promote_session(
    session_id: UUID,
    data: SessionPromotionInput,
    coordinator: Coordinator,
    db: Db,
):
    record = session_record(
        db,
        session_id,
        coordinator.workspace_id,
        lock=True,
    )
    existing = db.get(SessionPromotion, record.id)
    selected_event_ids = [str(item) for item in data.event_ids]
    selected_idea_ids = [str(item) for item in data.idea_ids]
    if record.workflow == "structured":
        if existing is not None and (
            existing.event_ids != selected_event_ids
            or existing.idea_ids != selected_idea_ids
        ):
            raise HTTPException(
                409, "This session used another promotion context."
            )
        return session_view(db, record)
    unsettled = db.exec(
        select(PromptRequest.id).where(
            PromptRequest.session_id == record.id,
            col(PromptRequest.status).in_(
                [
                    "waiting_for_owner",
                    "approved",
                    "starting",
                    "running",
                    "needs_input",
                    "cancellation_requested",
                ]
            ),
        )
    ).first()
    if unsettled is not None:
        raise HTTPException(
            409, "Settle active prompt requests before promotion."
        )
    events = db.exec(
        select(SessionEvent)
        .where(
            SessionEvent.session_id == record.id,
            col(SessionEvent.id).in_(data.event_ids),
        )
        .order_by(col(SessionEvent.sequence))
    ).all()
    if len(events) != len(data.event_ids) or any(
        event.kind not in {"message", "prompt_request", "agent_message"}
        for event in events
    ):
        raise HTTPException(422, "Select shared messages from this session.")
    ideas = db.exec(
        select(Idea).where(
            Idea.session_id == record.id,
            col(Idea.id).in_(data.idea_ids),
        )
    ).all()
    if len(ideas) != len(data.idea_ids) or any(
        idea.status != "accepted" for idea in ideas
    ):
        raise HTTPException(422, "Select accepted ideas from this session.")
    messages = []
    for event in events:
        author = (
            db.get(Member, event.author_member_id)
            if event.author_member_id
            else None
        )
        messages.append(
            {
                "kind": event.kind,
                "author": author.name if author else "Workspace",
                "body": event.body,
            }
        )
    idea_context = []
    for idea in ideas:
        author = db.get(Member, idea.author_member_id)
        if author is None:
            raise HTTPException(409, "Idea author is unavailable.")
        idea_context.append(
            {"title": idea.title, "body": idea.body, "author": author.name}
        )
    promotion = SessionPromotion(
        session_id=record.id,
        promoted_by_id=coordinator.id,
        event_ids=selected_event_ids,
        idea_ids=selected_idea_ids,
        context={
            "messages": messages,
            "ideas": idea_context,
        },
    )
    record.workflow = "structured"
    db.add(record)
    db.add(promotion)
    append_event(
        db,
        record,
        event_key=f"session-{record.id}-promoted",
        kind="system",
        body=(
            f"{coordinator.name} promoted this session to Structured delivery."
        ),
        author_member_id=coordinator.id,
    )
    db.commit()
    db.refresh(record)
    return session_view(db, record)


@router.post(
    "/api/permission-requests/{request_id}/decision",
    response_model=PermissionRequestView,
)
def decide_permission(
    request_id: UUID,
    data: PermissionDecisionInput,
    member: CurrentMember,
    db: Db,
):
    request = db.exec(
        select(AgentPermissionRequest)
        .where(AgentPermissionRequest.id == request_id)
        .with_for_update()
    ).first()
    attempt = (
        db.get(PromptAttempt, request.prompt_attempt_id) if request else None
    )
    prompt = (
        db.get(PromptRequest, attempt.prompt_request_id) if attempt else None
    )
    if (
        request is None
        or attempt is None
        or prompt is None
        or prompt.target_member_id != member.id
    ):
        raise HTTPException(
            404, "Permission request not found for this owner."
        )
    if request.status == data.decision:
        return permission_view(db, request)
    if request.status != "waiting":
        raise HTTPException(409, "This permission request is already decided.")
    record = session_record(
        db, prompt.session_id, member.workspace_id, lock=True
    )
    request.status = data.decision
    request.resolved_at = now()
    db.add(request)
    append_event(
        db,
        record,
        event_key=f"permission-{request.id}-{data.decision}",
        kind="prompt_status",
        body=f"{member.name} {data.decision} the Codex permission request.",
        author_member_id=member.id,
        data={
            "permission_request_id": str(request.id),
            "status": data.decision,
        },
    )
    db.commit()
    db.refresh(request)
    return permission_view(db, request)


@router.post(
    "/api/collaboration-sessions/{session_id}/ideas",
    response_model=IdeaView,
    status_code=201,
)
def create_idea(
    session_id: UUID,
    data: IdeaInput,
    response: Response,
    member: CurrentMember,
    db: Db,
):
    record = session_record(db, session_id, member.workspace_id, lock=True)
    require_participant(db, record.id, member.id)
    existing = db.exec(
        select(Idea).where(
            Idea.session_id == record.id,
            Idea.idea_key == data.idea_key,
        )
    ).first()
    if existing is not None:
        if (
            existing.author_member_id != member.id
            or existing.title != data.title
            or existing.body != data.body
        ):
            raise HTTPException(409, "This idea key has other content.")
        response.status_code = 200
        return idea_view(db, existing)
    idea = Idea(
        session_id=record.id,
        idea_key=data.idea_key,
        author_member_id=member.id,
        title=data.title,
        body=data.body,
    )
    db.add(idea)
    db.flush()
    append_event(
        db,
        record,
        event_key=f"idea-{data.idea_key}",
        kind="idea",
        body=f"{member.name} added the idea “{data.title}”.",
        author_member_id=member.id,
        data={"idea_id": str(idea.id), "status": idea.status},
    )
    db.commit()
    db.refresh(idea)
    return idea_view(db, idea)


@router.patch("/api/ideas/{idea_id}", response_model=IdeaView)
def edit_idea(
    idea_id: UUID,
    data: IdeaEdit,
    member: CurrentMember,
    db: Db,
):
    idea = db.exec(
        select(Idea).where(Idea.id == idea_id).with_for_update()
    ).first()
    record = (
        session_record(db, idea.session_id, member.workspace_id, lock=True)
        if idea
        else None
    )
    if idea is None or record is None or idea.author_member_id != member.id:
        raise HTTPException(404, "Editable idea not found.")
    if idea.status != "draft":
        raise HTTPException(409, "Only draft ideas can be edited.")
    idea.title = data.title
    idea.body = data.body
    idea.revision += 1
    idea.updated_at = now()
    db.add(idea)
    db.commit()
    db.refresh(idea)
    return idea_view(db, idea)


@router.post("/api/ideas/{idea_id}/status", response_model=IdeaView)
def update_idea_status(
    idea_id: UUID,
    data: IdeaStatusInput,
    coordinator: Coordinator,
    db: Db,
):
    idea = db.exec(
        select(Idea).where(Idea.id == idea_id).with_for_update()
    ).first()
    record = (
        session_record(
            db, idea.session_id, coordinator.workspace_id, lock=True
        )
        if idea
        else None
    )
    if idea is None or record is None:
        raise HTTPException(404, "Idea not found.")
    if idea.status == data.status:
        return idea_view(db, idea)
    if idea.status != "draft":
        raise HTTPException(409, "Decided ideas are immutable.")
    idea.status = data.status
    idea.updated_at = now()
    db.add(idea)
    append_event(
        db,
        record,
        event_key=f"idea-{idea.id}-{data.status}",
        kind="idea",
        body=f"{coordinator.name} marked “{idea.title}” {data.status}.",
        author_member_id=coordinator.id,
        data={
            "idea_id": str(idea.id),
            "status": data.status,
            "revision": idea.revision,
        },
    )
    db.commit()
    db.refresh(idea)
    return idea_view(db, idea)
