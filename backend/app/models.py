from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Annotated, Literal, Self
from uuid import UUID, uuid4

from pydantic import EmailStr, SecretStr, StringConstraints, model_validator
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel
from sqlmodel._compat import SQLModelConfig

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]
PlanKey = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=50,
        pattern=r"^[a-z0-9][a-z0-9-]*$",
    ),
]
Description = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=5000),
]
Detail = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=1000),
]
WorkReference = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=255,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
BranchReference = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=255,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]*$",
    ),
]
CommitSha = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=40,
        max_length=40,
        pattern=r"^[0-9a-fA-F]{40}$",
    ),
]
RepositoryName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=3,
        max_length=200,
        pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$",
    ),
]
CREDENTIAL_PATTERN = re.compile(
    r"(?i)(?:api[_ -]?key|access[_ -]?token|password|secret)"
    r"\s*[:=]\s*\S{8,}|\b(?:lin_api_|sk-|gh[pousr]_)"
    r"[a-z0-9_-]{12,}|authorization\s*:\s*(?:bearer|basic)\s+\S+|"
    r"\bAKIA[0-9A-Z]{16}\b|\bxox[baprs]-[a-z0-9-]{10,}|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----"
)


def now() -> datetime:
    return datetime.now(UTC)


class Workspace(SQLModel, table=True):
    __table_args__ = (CheckConstraint("id = 1"),)
    id: int = Field(default=1, primary_key=True)
    name: str


class Member(SQLModel, table=True):
    __table_args__ = (CheckConstraint("role IN ('coordinator', 'member')"),)
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    workspace_id: int = Field(default=1, foreign_key="workspace.id")
    name: str
    email: str = Field(unique=True, index=True)
    password_hash: str
    role: str = "member"
    joined_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class CollaborationSession(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint("workflow IN ('prompt', 'structured')"),
        CheckConstraint("permission_mode IN ('read_only', 'workspace_write')"),
        CheckConstraint("status IN ('active', 'archived')"),
        CheckConstraint(
            "(source_idea_id IS NULL AND source_idea_revision IS NULL) OR "
            "(source_idea_id IS NOT NULL AND source_idea_revision > 0)"
        ),
        UniqueConstraint("workspace_id", "session_key"),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    workspace_id: int = Field(foreign_key="workspace.id", index=True)
    session_key: str
    title: str
    workflow: str
    permission_mode: str
    status: str = "active"
    created_by_id: UUID = Field(foreign_key="member.id")
    source_idea_id: UUID | None = Field(
        default=None,
        sa_column=Column(
            Uuid(),
            ForeignKey(
                "idea.id",
                name="fk_collaboration_session_source_idea_id",
                use_alter=True,
            ),
            nullable=True,
        ),
    )
    source_idea_revision: int | None = None
    created_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class SessionParticipant(SQLModel, table=True):
    session_id: UUID = Field(
        primary_key=True,
        foreign_key="collaborationsession.id",
    )
    member_id: UUID = Field(primary_key=True, foreign_key="member.id")
    joined_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class SessionEvent(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint("sequence > 0"),
        CheckConstraint(
            "kind IN "
            "('message', 'prompt_request', 'prompt_status', 'agent_message', "
            "'permission_request', 'idea', 'system')"
        ),
        UniqueConstraint("session_id", "sequence"),
        UniqueConstraint("session_id", "event_key"),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    session_id: UUID = Field(
        foreign_key="collaborationsession.id",
        index=True,
    )
    sequence: int
    event_key: str
    kind: str
    author_member_id: UUID | None = Field(
        default=None, foreign_key="member.id"
    )
    body: str
    data: dict[str, object] = Field(
        default_factory=dict,
        sa_column=Column(JSONB, nullable=False),
    )
    created_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class PromptRequest(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint("permission_mode IN ('read_only', 'workspace_write')"),
        CheckConstraint(
            "status IN "
            "('waiting_for_owner', 'approved', 'declined', 'starting', "
            "'running', 'needs_input', 'cancellation_requested', 'completed', "
            "'failed', 'cancelled', 'interrupted')"
        ),
        UniqueConstraint("session_id", "request_key"),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    session_id: UUID = Field(
        foreign_key="collaborationsession.id",
        index=True,
    )
    request_key: str
    requester_member_id: UUID = Field(foreign_key="member.id")
    target_member_id: UUID = Field(foreign_key="member.id")
    prompt: str
    permission_mode: str
    status: str = "waiting_for_owner"
    environment_id: UUID | None = Field(
        default=None,
        foreign_key="localenvironment.id",
    )
    created_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    decided_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )
    updated_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    cancellation_requested_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )
    cancellation_delivered_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )


class PromptAttempt(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint("number > 0"),
        CheckConstraint(
            "status IN "
            "('starting', 'running', 'needs_input', 'completed', 'failed', "
            "'cancelled', 'interrupted')"
        ),
        CheckConstraint("backend IN ('legacy', 't3')"),
        CheckConstraint(
            "(backend = 'legacy' AND environment_id IS NOT NULL "
            "AND start_key IS NULL) OR "
            "(backend = 't3' AND environment_id IS NULL "
            "AND start_key IS NOT NULL)"
        ),
        UniqueConstraint("prompt_request_id", "number"),
        UniqueConstraint("prompt_request_id", "start_key"),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    prompt_request_id: UUID = Field(
        foreign_key="promptrequest.id",
        index=True,
    )
    environment_id: UUID | None = Field(
        default=None,
        foreign_key="localenvironment.id",
    )
    number: int
    status: str = "starting"
    backend: str = "legacy"
    start_key: str | None = None
    changed_files: list[dict[str, object]] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    checkpoint_ref: str | None = None
    external_turn_id: str | None = None
    started_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    completed_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )


class AgentPermissionRequest(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint("kind IN ('command', 'file_change')"),
        CheckConstraint("status IN ('waiting', 'approved', 'declined')"),
        UniqueConstraint("prompt_attempt_id", "request_key"),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    prompt_attempt_id: UUID = Field(
        foreign_key="promptattempt.id",
        index=True,
    )
    environment_id: UUID = Field(foreign_key="localenvironment.id")
    request_key: str
    kind: str
    summary: str
    status: str = "waiting"
    created_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    resolved_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )
    delivered_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )


class Idea(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'accepted', 'rejected')"),
        UniqueConstraint("session_id", "idea_key"),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    session_id: UUID = Field(
        foreign_key="collaborationsession.id",
        index=True,
    )
    idea_key: str
    author_member_id: UUID = Field(foreign_key="member.id")
    title: str
    body: str
    status: str = "draft"
    revision: int = Field(default=1, ge=1)
    created_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    updated_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class SessionPromotion(SQLModel, table=True):
    session_id: UUID = Field(
        primary_key=True,
        foreign_key="collaborationsession.id",
    )
    promoted_by_id: UUID = Field(foreign_key="member.id")
    event_ids: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    idea_ids: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    context: dict[str, object] = Field(sa_column=Column(JSONB, nullable=False))
    created_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class EnvironmentPairing(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    workspace_id: int = Field(foreign_key="workspace.id", index=True)
    member_id: UUID = Field(foreign_key="member.id", index=True)
    code_hash: str = Field(unique=True)
    environment_id: UUID | None = Field(
        default=None,
        foreign_key="localenvironment.id",
    )
    expires_at: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )
    used_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )


class LocalEnvironment(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint("platform IN ('windows', 'linux')"),
        CheckConstraint(
            "session_remaining IS NULL OR "
            "(session_remaining >= 0 AND session_remaining <= 100)"
        ),
        CheckConstraint(
            "weekly_remaining IS NULL OR "
            "(weekly_remaining >= 0 AND weekly_remaining <= 100)"
        ),
    )
    id: UUID = Field(primary_key=True)
    workspace_id: int = Field(foreign_key="workspace.id", index=True)
    member_id: UUID = Field(foreign_key="member.id", index=True)
    token_hash: str = Field(unique=True)
    token_ciphertext: str
    label: str
    platform: str
    capabilities: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    usage_sharing: bool = True
    session_remaining: float | None = None
    session_resets_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )
    weekly_remaining: float | None = None
    weekly_resets_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )
    usage_checked_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )
    last_seen_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    revoked: bool = False


class LoginSession(SQLModel, table=True):
    token_hash: str = Field(primary_key=True)
    member_id: UUID = Field(foreign_key="member.id", index=True)
    expires_at: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )


class Invitation(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    workspace_id: int = Field(default=1, foreign_key="workspace.id")
    email: str = Field(index=True)
    token_hash: str = Field(unique=True)
    expires_at: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )
    used: bool = False


class AuthAttempt(SQLModel, table=True):
    key: str = Field(primary_key=True)
    started_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    count: int = 0


class AgentCredential(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    member_id: UUID = Field(foreign_key="member.id", index=True)
    token_hash: str = Field(unique=True)
    expires_at: datetime = Field(
        sa_column=Column(DateTime(timezone=True), nullable=False)
    )
    revoked: bool = False


class WorkSession(SQLModel, table=True):
    id: UUID = Field(primary_key=True)
    member_id: UUID = Field(foreign_key="member.id", index=True)
    credential_id: UUID = Field(foreign_key="agentcredential.id")
    label: str
    summary: str = "Connection checked."
    superseded: bool = False
    last_reported_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class LinearConnection(SQLModel, table=True):
    workspace_id: int = Field(primary_key=True, foreign_key="workspace.id")
    team_id: str
    team_name: str
    api_key_ciphertext: str
    connected_by_id: UUID = Field(foreign_key="member.id")
    connected_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class LinearMemberMapping(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("workspace_id", "linear_user_id"),)
    member_id: UUID = Field(primary_key=True, foreign_key="member.id")
    workspace_id: int = Field(foreign_key="workspace.id", index=True)
    linear_user_id: str
    linear_name: str
    linear_email: str


class GitHubConnection(SQLModel, table=True):
    workspace_id: int = Field(primary_key=True, foreign_key="workspace.id")
    repository_id: str
    repository: str
    repository_url: str
    default_branch: str
    required_checks: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    required_checks_known: bool = True
    token_ciphertext: str
    connected_by_id: UUID = Field(foreign_key="member.id")
    connected_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class GitHubMemberMapping(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("workspace_id", "github_user_id"),)
    member_id: UUID = Field(primary_key=True, foreign_key="member.id")
    workspace_id: int = Field(foreign_key="workspace.id", index=True)
    github_user_id: str
    github_login: str


class PlanProposal(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'approved')"),
        CheckConstraint("revision > 0"),
        CheckConstraint("approved_revision IS NULL OR approved_revision > 0"),
        CheckConstraint(
            "sync_state IN "
            "('not_started', 'pending', 'syncing', 'synced', "
            "'failed', 'uncertain')"
        ),
        UniqueConstraint("workspace_id", "submission_key"),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    workspace_id: int = Field(foreign_key="workspace.id", index=True)
    submission_key: str
    collaboration_session_id: UUID | None = Field(
        default=None,
        foreign_key="collaborationsession.id",
    )
    title: str
    status: str = "draft"
    revision: int = 1
    approved_revision: int | None = None
    submitted_by_id: UUID = Field(foreign_key="member.id")
    approved_by_id: UUID | None = Field(default=None, foreign_key="member.id")
    sync_state: str = "not_started"
    sync_error: str | None = None
    created_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    approved_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )


class PlanItem(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint("position >= 0"),
        UniqueConstraint("proposal_id", "key"),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    proposal_id: UUID = Field(foreign_key="planproposal.id", index=True)
    key: str
    position: int
    title: str
    description: str
    acceptance_criteria: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    suggested_owner_member_id: UUID = Field(foreign_key="member.id")
    owner_rationale: str
    context: str
    contracts: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    dependencies: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    linear_issue_id: str | None = Field(default=None, unique=True)
    linear_identifier: str | None = None
    linear_url: str | None = None


class SyncOperation(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint("attempts >= 0"),
        CheckConstraint(
            "state IN "
            "('pending', 'running', 'succeeded', 'failed', 'uncertain')"
        ),
    )
    plan_item_id: UUID = Field(
        primary_key=True,
        foreign_key="planitem.id",
    )
    state: str = "pending"
    attempts: int = 0
    started_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )
    completed_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )
    last_error: str | None = None


class DependencySyncOperation(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint("attempts >= 0"),
        CheckConstraint(
            "state IN "
            "('pending', 'running', 'succeeded', 'failed', 'uncertain')"
        ),
    )
    plan_item_id: UUID = Field(
        primary_key=True,
        foreign_key="planitem.id",
    )
    prerequisite_plan_item_id: UUID = Field(
        primary_key=True,
        foreign_key="planitem.id",
    )
    linear_relation_id: str | None = None
    state: str = "pending"
    attempts: int = 0
    started_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )
    completed_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )
    last_error: str | None = None


class EarlyStartAuthorization(SQLModel, table=True):
    plan_item_id: UUID = Field(
        primary_key=True,
        foreign_key="planitem.id",
    )
    prerequisite_plan_item_id: UUID = Field(
        primary_key=True,
        foreign_key="planitem.id",
    )
    contract: str
    authorized_by_id: UUID = Field(foreign_key="member.id")
    created_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class ContextRevision(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint("revision > 0"),
        CheckConstraint("source_plan_revision > 0"),
        UniqueConstraint("plan_item_id", "revision"),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    plan_item_id: UUID = Field(foreign_key="planitem.id", index=True)
    reassessment_id: UUID | None = Field(
        default=None,
        foreign_key="reassessment.id",
        index=True,
    )
    revision: int = 1
    source_plan_revision: int
    approved_spec: dict[str, str] = Field(
        sa_column=Column(JSONB, nullable=False)
    )
    acceptance_criteria: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    context: str
    contracts: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    dependencies: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    upstream_evidence: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    blockers: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    valid: bool = True
    created_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class Reassessment(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint("source IN ('linear', 'decision')"),
        CheckConstraint("status IN ('pending', 'approved')"),
        UniqueConstraint("plan_item_id", "source_key"),
        Index(
            "uq_reassessment_pending_task",
            "plan_item_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    plan_item_id: UUID = Field(foreign_key="planitem.id", index=True)
    source_key: str
    source: str
    status: str = "pending"
    summary: str
    before_state: dict[str, object] = Field(
        sa_column=Column(JSONB, nullable=False)
    )
    after_state: dict[str, object] = Field(
        sa_column=Column(JSONB, nullable=False)
    )
    changed_fields: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    affected_task_ids: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    previous_owner_member_id: UUID = Field(foreign_key="member.id")
    proposed_owner_member_id: UUID = Field(foreign_key="member.id")
    created_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    approved_by_id: UUID | None = Field(default=None, foreign_key="member.id")
    approved_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )


class TaskClaim(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint("status IN ('active', 'released', 'invalidated')"),
        Index(
            "uq_taskclaim_active_task",
            "plan_item_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index(
            "uq_taskclaim_active_session",
            "work_session_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    plan_item_id: UUID = Field(foreign_key="planitem.id", index=True)
    work_session_id: UUID = Field(foreign_key="worksession.id", index=True)
    member_id: UUID = Field(foreign_key="member.id", index=True)
    context_revision_id: UUID = Field(foreign_key="contextrevision.id")
    acknowledged_context_revision_id: UUID | None = Field(
        default=None,
        foreign_key="contextrevision.id",
    )
    branch: str
    worktree: str
    status: str = "active"
    claimed_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    acknowledged_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )


class BranchLease(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint(
            "status IN ('reserved', 'active', 'review', 'merged', "
            "'needs_attention', 'reassigned', 'abandoned')"
        ),
        CheckConstraint("ahead_count >= 0"),
        CheckConstraint("behind_count >= 0"),
        CheckConstraint(
            "(plan_item_id IS NOT NULL)::int + "
            "(prompt_request_id IS NOT NULL)::int = 1"
        ),
        Index(
            "uq_branchlease_open_branch",
            "workspace_id",
            "repository",
            "normalized_branch",
            unique=True,
            postgresql_where=text(
                "status IN ('reserved', 'active', 'review', "
                "'needs_attention', 'reassigned')"
            ),
        ),
        Index(
            "uq_branchlease_pending_branch",
            "workspace_id",
            "repository",
            "normalized_pending_branch",
            unique=True,
            postgresql_where=text(
                "normalized_pending_branch IS NOT NULL AND "
                "status IN ('reserved', 'active', 'review', "
                "'needs_attention', 'reassigned')"
            ),
        ),
        UniqueConstraint("plan_item_id"),
        UniqueConstraint("prompt_request_id"),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    workspace_id: int = Field(foreign_key="workspace.id", index=True)
    repository: str
    branch: str
    normalized_branch: str
    plan_item_id: UUID | None = Field(
        default=None,
        foreign_key="planitem.id",
    )
    prompt_request_id: UUID | None = Field(
        default=None,
        foreign_key="promptrequest.id",
    )
    owner_member_id: UUID = Field(foreign_key="member.id", index=True)
    reservation_key: str
    confirmation_key: str | None = None
    environment_key: str | None = None
    base_branch: str
    base_commit: str | None = None
    head_commit: str | None = None
    ahead_count: int = 0
    behind_count: int = 0
    working_tree_clean: bool = False
    run_active: bool = False
    status: str = "reserved"
    pending_branch: str | None = None
    normalized_pending_branch: str | None = None
    move_requested_by_id: UUID | None = Field(
        default=None,
        foreign_key="member.id",
    )
    move_approved_by_id: UUID | None = Field(
        default=None,
        foreign_key="member.id",
    )
    move_request_key: str | None = None
    last_error: str | None = None
    freshness_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )
    created_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    confirmed_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )
    updated_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    closed_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )


class TaskReassignment(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint("attempts >= 0"),
        CheckConstraint(
            "state IN ('pending', 'synced', 'failed', 'uncertain')"
        ),
        UniqueConstraint("plan_item_id", "request_key"),
        Index(
            "uq_taskreassignment_open",
            "plan_item_id",
            unique=True,
            postgresql_where=text("state != 'synced'"),
        ),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    plan_item_id: UUID = Field(foreign_key="planitem.id", index=True)
    request_key: str
    previous_owner_member_id: UUID = Field(foreign_key="member.id")
    new_owner_member_id: UUID = Field(foreign_key="member.id")
    initiated_by_id: UUID = Field(foreign_key="member.id")
    unfinished_work: str
    state: str = "pending"
    attempts: int = 0
    last_error: str | None = None
    created_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    completed_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )


class TaskReport(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint("kind IN ('progress', 'blocker')"),
        CheckConstraint(
            "blocker_kind IS NULL OR blocker_kind IN "
            "('implementation', 'scope', 'contract')"
        ),
        UniqueConstraint("claim_id", "report_key"),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    claim_id: UUID = Field(foreign_key="taskclaim.id", index=True)
    context_revision_id: UUID = Field(foreign_key="contextrevision.id")
    report_key: str
    kind: str
    blocker_kind: str | None = None
    summary: str
    changed_files: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    contracts: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    evidence: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    created_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class CoordinationDecision(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint("kind IN ('scope', 'contract')"),
        CheckConstraint("status IN ('open', 'resolved')"),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    workspace_id: int = Field(foreign_key="workspace.id", index=True)
    report_id: UUID = Field(foreign_key="taskreport.id", unique=True)
    kind: str
    status: str = "open"
    affected_task_ids: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    resolution: str | None = None
    resolved_by_id: UUID | None = Field(default=None, foreign_key="member.id")
    created_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    resolved_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )


class ReviewHandoff(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint("pull_number > 0"),
        CheckConstraint("status IN ('awaiting_review', 'merged')"),
        CheckConstraint(
            "policy_status IN ('pending', 'compliant', 'violation')"
        ),
        CheckConstraint(
            "linear_sync_state IN "
            "('not_started', 'pending', 'synced', 'failed', 'uncertain')"
        ),
        UniqueConstraint("repository_id", "pull_request_id"),
    )
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    claim_id: UUID = Field(foreign_key="taskclaim.id", unique=True)
    context_revision_id: UUID = Field(foreign_key="contextrevision.id")
    repository_id: str
    pull_request_id: str
    pull_number: int
    pull_request_url: str
    base_branch: str
    head_branch: str
    head_sha: str
    status: str = "awaiting_review"
    verification_evidence: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    checks: list[dict[str, str | None]] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    peer_review: dict[str, str] | None = Field(
        default=None,
        sa_column=Column(JSONB, nullable=True),
    )
    policy_status: str = "pending"
    policy_violations: list[str] = Field(
        default_factory=list,
        sa_column=Column(JSONB, nullable=False),
    )
    merge_commit_sha: str | None = None
    linear_sync_state: str = "not_started"
    last_error: str | None = None
    submitted_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    refreshed_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )
    merged_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )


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
    return PublicMember(
        id=str(member.id),
        name=member.name,
        email=member.email,
        role=member.role,
    )


class CollaborationSessionCreate(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    session_key: PlanKey
    title: Name
    workflow: Literal["prompt", "structured"]
    permission_mode: Literal["read_only", "workspace_write"]
    participant_ids: list[UUID] = Field(min_length=1, max_length=3)
    source_idea_id: UUID | None = None

    @model_validator(mode="after")
    def valid_participants(self) -> Self:
        if len(self.participant_ids) != len(set(self.participant_ids)):
            raise ValueError("Each participant may appear once.")
        return self


class SessionMessageInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    event_key: PlanKey
    body: Description

    @model_validator(mode="after")
    def no_credentials(self) -> Self:
        if CREDENTIAL_PATTERN.search(self.body):
            raise ValueError("Shared messages must not include credentials.")
        return self


class PromptRequestInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    request_key: PlanKey
    target_member_id: UUID
    prompt: Description
    permission_mode: Literal["read_only", "workspace_write"]

    @model_validator(mode="after")
    def no_credentials(self) -> Self:
        if CREDENTIAL_PATTERN.search(self.prompt):
            raise ValueError("Shared prompts must not include credentials.")
        return self


class IdeaInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    idea_key: PlanKey
    title: Name
    body: Description

    @model_validator(mode="after")
    def no_credentials(self) -> Self:
        if CREDENTIAL_PATTERN.search(f"{self.title}\n{self.body}"):
            raise ValueError("Ideas must not include credentials.")
        return self


class IdeaStatusInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    status: Literal["draft", "accepted", "rejected"]


class IdeaEdit(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    title: Name
    body: Description

    @model_validator(mode="after")
    def no_credentials(self) -> Self:
        if CREDENTIAL_PATTERN.search(f"{self.title}\n{self.body}"):
            raise ValueError("Ideas must not include credentials.")
        return self


class CollaborationSessionSummary(SQLModel):
    id: UUID
    title: str
    workflow: Literal["prompt", "structured"]
    permission_mode: Literal["read_only", "workspace_write"]
    status: Literal["active", "archived"]
    created_by: PublicMember
    participant_ids: list[UUID]
    source_idea_id: UUID | None
    source_idea_revision: int | None
    created_at: datetime
    last_event_at: datetime | None


class SessionEventView(SQLModel):
    id: UUID
    sequence: int
    event_key: str
    kind: Literal[
        "message",
        "prompt_request",
        "prompt_status",
        "agent_message",
        "permission_request",
        "idea",
        "system",
    ]
    author: PublicMember | None
    body: str
    data: dict[str, object]
    created_at: datetime


class PromptAttemptView(SQLModel):
    id: UUID
    number: int
    environment_id: UUID | None
    backend: Literal["legacy", "t3"]
    changed_files: list[dict[str, object]]
    checkpoint_ref: str | None
    external_turn_id: str | None
    status: Literal[
        "starting",
        "running",
        "needs_input",
        "completed",
        "failed",
        "cancelled",
        "interrupted",
    ]
    started_at: datetime
    completed_at: datetime | None


class PromptRequestView(SQLModel):
    id: UUID
    request_key: str
    requester: PublicMember
    target: PublicMember
    prompt: str
    permission_mode: Literal["read_only", "workspace_write"]
    status: Literal[
        "waiting_for_owner",
        "approved",
        "declined",
        "starting",
        "running",
        "needs_input",
        "cancellation_requested",
        "completed",
        "failed",
        "cancelled",
        "interrupted",
    ]
    created_at: datetime
    decided_at: datetime | None
    attempts: list[PromptAttemptView]
    branch_lease: BranchLeaseView | None


class IdeaView(SQLModel):
    id: UUID
    author: PublicMember
    title: str
    body: str
    status: Literal["draft", "accepted", "rejected"]
    revision: int
    created_at: datetime
    updated_at: datetime


class PermissionRequestView(SQLModel):
    id: UUID
    prompt_request_id: UUID
    attempt_id: UUID
    owner: PublicMember
    kind: Literal["command", "file_change"]
    summary: str
    status: Literal["waiting", "approved", "declined"]
    created_at: datetime
    resolved_at: datetime | None


class SessionPromotionView(SQLModel):
    promoted_by: PublicMember
    event_ids: list[UUID]
    idea_ids: list[UUID]
    context: dict[str, object]
    created_at: datetime


class CollaborationSessionView(SQLModel):
    session: CollaborationSessionSummary
    participants: list[PublicMember]
    events: list[SessionEventView]
    prompt_requests: list[PromptRequestView]
    permission_requests: list[PermissionRequestView]
    ideas: list[IdeaView]
    source_idea: IdeaView | None
    promotion: SessionPromotionView | None
    warnings: list[str]


class SessionPromotionInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    event_ids: list[UUID] = Field(default_factory=list, max_length=100)
    idea_ids: list[UUID] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def selected_context(self) -> Self:
        if not self.event_ids and not self.idea_ids:
            raise ValueError("Select messages or accepted ideas to promote.")
        if len(self.event_ids) != len(set(self.event_ids)) or len(
            self.idea_ids
        ) != len(set(self.idea_ids)):
            raise ValueError("Promotion selections must be unique.")
        return self


class EnvironmentPairingIssued(SQLModel):
    code: str
    expires_at: datetime


class EnvironmentPairInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    code: str = Field(min_length=20, max_length=80)
    environment_id: UUID
    label: Name
    platform: Literal["windows", "linux"]


class EnvironmentCredentialIssued(SQLModel):
    environment_id: UUID
    token: str
    member: PublicMember


class EnvironmentHeartbeatInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    capabilities: list[Name] = Field(default_factory=list, max_length=20)
    usage_sharing: bool = True
    session_remaining: float | None = Field(default=None, ge=0, le=100)
    session_resets_at: datetime | None = None
    weekly_remaining: float | None = Field(default=None, ge=0, le=100)
    weekly_resets_at: datetime | None = None
    usage_checked_at: datetime | None = None

    @model_validator(mode="after")
    def valid_usage(self) -> Self:
        timestamps = (
            self.session_resets_at,
            self.weekly_resets_at,
            self.usage_checked_at,
        )
        if any(
            value is not None and value.tzinfo is None for value in timestamps
        ):
            raise ValueError("Usage timestamps must include a timezone.")
        if not self.usage_sharing and any(
            value is not None
            for value in (
                self.session_remaining,
                self.session_resets_at,
                self.weekly_remaining,
                self.weekly_resets_at,
                self.usage_checked_at,
            )
        ):
            raise ValueError("Private usage reports must omit usage values.")
        return self


class EnvironmentPromptEventInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    event_key: PlanKey
    prompt_request_id: UUID
    attempt_id: UUID
    status: Literal[
        "running",
        "needs_input",
        "completed",
        "failed",
        "cancelled",
        "interrupted",
    ]
    body: Detail

    @model_validator(mode="after")
    def no_credentials(self) -> Self:
        if CREDENTIAL_PATTERN.search(self.body):
            raise ValueError("Agent events must not include credentials.")
        return self


class T3PromptStartInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    start_key: PlanKey


class T3PromptStartView(SQLModel):
    prompt_request_id: UUID
    attempt_id: UUID
    prompt: str
    permission_mode: Literal["read_only", "workspace_write"]
    status: Literal[
        "starting",
        "running",
        "needs_input",
        "completed",
        "failed",
        "cancelled",
        "interrupted",
    ]


class T3ChangedFile(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    path: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
    ]
    kind: Name
    additions: int = Field(ge=0)
    deletions: int = Field(ge=0)

    @model_validator(mode="after")
    def safe_relative_path(self) -> Self:
        if (
            self.path.startswith(("/", "\\"))
            or re.match(r"^[A-Za-z]:[\\/]", self.path)
            or ".." in self.path.replace("\\", "/").split("/")
            or CREDENTIAL_PATTERN.search(self.path)
        ):
            raise ValueError("Changed files must use safe repository paths.")
        return self


class T3PromptEventInput(EnvironmentPromptEventInput):
    changed_files: list[T3ChangedFile] = Field(
        default_factory=list,
        max_length=200,
    )
    checkpoint_ref: Detail | None = None
    external_turn_id: Detail | None = None

    @model_validator(mode="after")
    def terminal_evidence(self) -> Self:
        if self.status in {"running", "needs_input"} and (
            self.changed_files or self.checkpoint_ref
        ):
            raise ValueError("Checkpoint evidence requires a stopped attempt.")
        if self.checkpoint_ref and CREDENTIAL_PATTERN.search(
            self.checkpoint_ref
        ):
            raise ValueError(
                "Checkpoint references must not include credentials."
            )
        if self.status == "running" and not self.external_turn_id:
            raise ValueError("Running T3 events require the provider turn ID.")
        if self.external_turn_id and CREDENTIAL_PATTERN.search(
            self.external_turn_id
        ):
            raise ValueError("Provider turn IDs must not include credentials.")
        return self


class EnvironmentPermissionRequestInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    event_key: PlanKey
    prompt_request_id: UUID
    attempt_id: UUID
    request_key: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=128),
    ]
    kind: Literal["command", "file_change"]
    summary: Detail

    @model_validator(mode="after")
    def no_credentials(self) -> Self:
        if CREDENTIAL_PATTERN.search(self.summary):
            raise ValueError(
                "Permission requests must not include credentials."
            )
        return self


class PermissionDecisionInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    decision: Literal["approved", "declined"]


class LocalEnvironmentView(SQLModel):
    id: UUID
    member: PublicMember
    label: str
    platform: Literal["windows", "linux"]
    connection: Literal["connected", "offline"]
    capabilities: list[str]
    usage_state: Literal[
        "available", "low", "exhausted", "stale", "unknown", "private"
    ]
    session_remaining: float | None
    session_resets_at: datetime | None
    weekly_remaining: float | None
    weekly_resets_at: datetime | None
    usage_checked_at: datetime | None
    last_seen_at: datetime


class InviteInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    email: EmailStr


class JoinInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    token: str = Field(min_length=32, max_length=128)
    name: Name
    password: str = Field(min_length=12, max_length=128)


class AgentCredentialIssued(SQLModel):
    token: str
    expires_at: datetime


class WorkspaceIdentity(SQLModel):
    name: str


class AgentIdentity(SQLModel):
    member: PublicMember
    workspace: WorkspaceIdentity


class SessionReport(SQLModel):
    id: UUID
    member_id: UUID
    label: str
    summary: str
    last_reported_at: datetime
    freshness: Literal["recent", "unknown"]


class SessionInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    id: UUID
    label: Name


class ActivityInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    summary: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=280),
    ]


class LinearAPIKeyInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    api_key: SecretStr = Field(min_length=20, max_length=256)


class LinearUserView(SQLModel):
    id: str
    name: str
    email: str


class LinearTeamView(SQLModel):
    id: str
    name: str
    members: list[LinearUserView]


class LinearInspectionView(SQLModel):
    teams: list[LinearTeamView]


class LinearMappingInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    member_id: UUID
    linear_user_id: Annotated[str, Field(min_length=1, max_length=80)]


class LinearConnectionInput(LinearAPIKeyInput):
    team_id: Annotated[str, Field(min_length=1, max_length=80)]
    mappings: list[LinearMappingInput] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def unique_mappings(self) -> Self:
        member_ids = [mapping.member_id for mapping in self.mappings]
        linear_ids = [mapping.linear_user_id for mapping in self.mappings]
        if len(member_ids) != len(set(member_ids)) or len(linear_ids) != len(
            set(linear_ids)
        ):
            raise ValueError(
                "Each member and Linear user must be mapped once."
            )
        return self


class LinearTeamIdentity(SQLModel):
    id: str
    name: str


class LinearMappingView(SQLModel):
    member_id: UUID
    linear_user_id: str
    linear_name: str
    linear_email: str


class LinearConnectionView(SQLModel):
    connected: bool
    team: LinearTeamIdentity | None = None
    mappings: list[LinearMappingView] = Field(default_factory=list)


class GitHubTokenInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    token: SecretStr = Field(min_length=20, max_length=256)
    repository: RepositoryName


class GitHubCollaboratorView(SQLModel):
    id: str
    login: str


class GitHubRepositoryView(SQLModel):
    id: str
    name: str
    url: str
    default_branch: str
    required_checks: list[str]
    required_checks_known: bool


class GitHubBranchView(SQLModel):
    name: str
    sha: str
    protected: bool
    default: bool


class GitHubBranchesView(SQLModel):
    branches: list[GitHubBranchView]
    fetched_at: datetime


class GitHubInspectionView(SQLModel):
    repository: GitHubRepositoryView
    collaborators: list[GitHubCollaboratorView]


class GitHubMappingInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    member_id: UUID
    github_user_id: Annotated[str, Field(min_length=1, max_length=80)]


class GitHubConnectionInput(GitHubTokenInput):
    mappings: list[GitHubMappingInput] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def unique_mappings(self) -> Self:
        member_ids = [mapping.member_id for mapping in self.mappings]
        github_ids = [mapping.github_user_id for mapping in self.mappings]
        if len(member_ids) != len(set(member_ids)) or len(github_ids) != len(
            set(github_ids)
        ):
            raise ValueError(
                "Each member and GitHub collaborator must be mapped once."
            )
        return self


class GitHubMappingView(SQLModel):
    member_id: UUID
    github_user_id: str
    github_login: str


class GitHubConnectionView(SQLModel):
    connected: bool
    repository: GitHubRepositoryView | None = None
    mappings: list[GitHubMappingView] = Field(default_factory=list)


class PlanItemInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    key: PlanKey
    title: Name
    description: Description
    acceptance_criteria: list[Detail] = Field(min_length=1, max_length=20)
    suggested_owner_member_id: UUID
    owner_rationale: Detail
    context: Annotated[
        str,
        StringConstraints(strip_whitespace=True, max_length=5000),
    ] = ""
    contracts: list[Detail] = Field(default_factory=list, max_length=20)
    dependencies: list[PlanKey] = Field(default_factory=list, max_length=20)


class PlanContent(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    title: Name
    tasks: list[PlanItemInput] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def valid_dependencies(self) -> Self:
        keys = [task.key for task in self.tasks]
        if len(keys) != len(set(keys)):
            raise ValueError("Task keys must be unique within a proposal.")
        key_set = set(keys)
        graph = {task.key: set(task.dependencies) for task in self.tasks}
        if any(
            dependency not in key_set or dependency == key
            for key, dependencies in graph.items()
            for dependency in dependencies
        ):
            raise ValueError(
                "Dependencies must reference another proposal task."
            )
        remaining = dict(graph)
        while remaining:
            ready = [
                key
                for key, dependencies in remaining.items()
                if dependencies.isdisjoint(remaining)
            ]
            if not ready:
                raise ValueError("Task dependencies must not contain a cycle.")
            for key in ready:
                del remaining[key]
        content = [self.title]
        for task in self.tasks:
            content.extend(
                [
                    task.title,
                    task.description,
                    task.owner_rationale,
                    task.context,
                    *task.acceptance_criteria,
                    *task.contracts,
                ]
            )
        if any(CREDENTIAL_PATTERN.search(value) for value in content):
            raise ValueError("Plan content must not include credentials.")
        return self


class PlanSubmission(PlanContent):
    submission_key: PlanKey
    collaboration_session_id: UUID | None = None


class PlanEdit(PlanContent):
    revision: int = Field(ge=1)


class PlanApprovalInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    continuation_task_id: UUID | None = None


class PlanItemView(SQLModel):
    id: UUID
    key: str
    position: int
    title: str
    description: str
    acceptance_criteria: list[str]
    suggested_owner_member_id: UUID
    owner_rationale: str
    context: str
    contracts: list[str]
    dependencies: list[str]
    linear_issue_id: str | None
    linear_identifier: str | None
    linear_url: str | None


class PlanView(SQLModel):
    id: UUID
    collaboration_session_id: UUID | None
    title: str
    status: Literal["draft", "approved"]
    revision: int
    approved_revision: int | None
    sync_state: Literal[
        "not_started",
        "pending",
        "syncing",
        "synced",
        "failed",
        "uncertain",
    ]
    sync_error: str | None
    tasks: list[PlanItemView]


class BranchLeaseView(SQLModel):
    id: UUID
    repository: str
    branch: str
    plan_item_id: UUID | None
    prompt_request_id: UUID | None
    owner: PublicMember
    environment_key: str | None
    base_branch: str
    base_commit: str | None
    head_commit: str | None
    ahead_count: int
    behind_count: int
    working_tree_clean: bool
    run_active: bool
    status: Literal[
        "reserved",
        "active",
        "review",
        "merged",
        "needs_attention",
        "reassigned",
        "abandoned",
    ]
    pending_branch: str | None
    move_requested_by_id: UUID | None
    move_approved_by_id: UUID | None
    move_request_key: str | None
    last_error: str | None
    freshness_at: datetime | None
    created_at: datetime
    confirmed_at: datetime | None
    updated_at: datetime
    closed_at: datetime | None


class BranchReservationInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    reservation_key: PlanKey
    branch: BranchReference


class BranchCheckoutConfirmationInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    confirmation_key: PlanKey
    environment_key: WorkReference
    base_commit: CommitSha
    head_commit: CommitSha
    ahead_count: int = Field(ge=0)
    behind_count: int = Field(ge=0)
    clean: bool


class BranchEvidenceInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    event_key: PlanKey
    environment_key: WorkReference
    base_commit: CommitSha
    head_commit: CommitSha
    ahead_count: int = Field(ge=0)
    behind_count: int = Field(ge=0)
    clean: bool
    run_active: bool
    remote_exists: bool
    error: Detail | None = None


class BranchMoveRequestInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    request_key: PlanKey
    branch: BranchReference


class BranchMoveApprovalInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    request_key: PlanKey
    approved: bool


class BranchAbandonInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    event_key: PlanKey
    reason: Detail


class ClaimInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    task_id: UUID


class EarlyStartInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    contract: Detail


class AcknowledgmentInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    context_revision_id: UUID


class ContextPackageView(SQLModel):
    id: UUID
    revision: int
    approved_spec: dict[str, str]
    acceptance_criteria: list[str]
    context: str
    contracts: list[str]
    dependencies: list[str]
    upstream_evidence: list[str]
    blockers: list[str]
    valid: bool
    repository_instructions: list[str]


class ClaimedTaskView(SQLModel):
    id: UUID
    key: str
    title: str
    owner_member_id: UUID
    linear_identifier: str


class ClaimView(SQLModel):
    id: UUID
    status: Literal["active", "released", "invalidated"]
    member_id: UUID
    work_session_id: UUID
    branch: str
    worktree: str
    branch_lease: BranchLeaseView | None
    claimed_at: datetime
    acknowledged_context_revision: int | None
    activity: SessionReport
    task: ClaimedTaskView
    context: ContextPackageView


class NextClaimView(SQLModel):
    claim: ClaimView | None
    reason: str


class TaskReportInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    report_key: PlanKey
    kind: Literal["progress", "blocker"]
    blocker_kind: Literal["implementation", "scope", "contract"] | None = None
    summary: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=280),
    ]
    changed_files: list[WorkReference] = Field(
        default_factory=list, max_length=50
    )
    contracts: list[Detail] = Field(default_factory=list, max_length=20)
    evidence: list[WorkReference] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def valid_report(self) -> Self:
        if self.kind == "blocker" and self.blocker_kind is None:
            raise ValueError("Blocker reports require a blocker kind.")
        if self.kind == "progress" and self.blocker_kind is not None:
            raise ValueError("Progress reports cannot set a blocker kind.")
        content = [
            self.summary,
            *self.changed_files,
            *self.contracts,
            *self.evidence,
        ]
        if any(CREDENTIAL_PATTERN.search(value) for value in content):
            raise ValueError("Task reports must not include credentials.")
        return self


class DecisionResolutionInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    resolution: Detail


class ReassessmentApprovalInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    unfinished_work: Detail | None = None

    @model_validator(mode="after")
    def no_credentials(self) -> Self:
        if self.unfinished_work and CREDENTIAL_PATTERN.search(
            self.unfinished_work
        ):
            raise ValueError("Unfinished work must not include credentials.")
        return self


class OverlapView(SQLModel):
    task_id: UUID
    key: str
    title: str
    reasons: list[str]


class TaskReportView(SQLModel):
    id: UUID
    report_key: str
    kind: Literal["progress", "blocker"]
    blocker_kind: Literal["implementation", "scope", "contract"] | None
    summary: str
    changed_files: list[str]
    contracts: list[str]
    evidence: list[str]
    created_at: datetime
    author: PublicMember
    freshness: Literal["recent", "unknown"]
    overlaps: list[OverlapView]


class DecisionTaskView(SQLModel):
    id: UUID
    key: str
    title: str


class CoordinationDecisionView(SQLModel):
    id: UUID
    kind: Literal["scope", "contract"]
    status: Literal["open", "resolved"]
    summary: str
    evidence: list[str]
    affected_tasks: list[DecisionTaskView]
    reported_by: PublicMember
    created_at: datetime
    resolution: str | None
    resolved_by: PublicMember | None
    resolved_at: datetime | None


class ReassignmentInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    request_key: PlanKey
    new_owner_member_id: UUID
    unfinished_work: Detail

    @model_validator(mode="after")
    def no_credentials(self) -> Self:
        if CREDENTIAL_PATTERN.search(self.unfinished_work):
            raise ValueError(
                "Unfinished-work handling must not include credentials."
            )
        return self


class ReviewHandoffInput(SQLModel):
    model_config = SQLModelConfig(extra="forbid")
    pull_number: int = Field(ge=1)
    verification_evidence: list[Detail] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def no_credentials(self) -> Self:
        if any(
            CREDENTIAL_PATTERN.search(value)
            for value in self.verification_evidence
        ):
            raise ValueError(
                "Verification evidence must not include credentials."
            )
        return self


class ReassignmentView(SQLModel):
    id: UUID
    task_id: UUID
    request_key: str
    previous_owner: PublicMember
    new_owner: PublicMember
    unfinished_work: str
    state: Literal["pending", "synced", "failed", "uncertain"]
    attempts: int
    last_error: str | None
    created_at: datetime
    completed_at: datetime | None


class ResumeView(SQLModel):
    claim: ClaimView | None
    decisions: list[CoordinationDecisionView]


class ReviewHandoffView(SQLModel):
    id: UUID
    claim_id: UUID
    member_id: UUID
    task: ClaimedTaskView
    pull_number: int
    pull_request_url: str
    base_branch: str
    head_branch: str
    head_sha: str
    status: Literal["awaiting_review", "merged"]
    verification_evidence: list[str]
    required_checks: list[str]
    required_checks_known: bool
    checks: list[dict[str, str | None]]
    peer_review: dict[str, str] | None
    policy_status: Literal["pending", "compliant", "violation"]
    policy_violations: list[str]
    merge_commit_sha: str | None
    linear_sync_state: Literal[
        "not_started", "pending", "synced", "failed", "uncertain"
    ]
    last_error: str | None
    submitted_at: datetime
    refreshed_at: datetime | None
    merged_at: datetime | None


class ContextDiffItem(SQLModel):
    field: str
    before: str
    after: str


class ReassessmentView(SQLModel):
    id: UUID
    source: Literal["linear", "decision"]
    status: Literal["pending", "approved"]
    summary: str
    changed_fields: list[str]
    affected_tasks: list[DecisionTaskView]
    previous_owner: PublicMember
    proposed_owner: PublicMember
    created_at: datetime
    approved_at: datetime | None


class DependencyView(SQLModel):
    task_id: UUID
    key: str
    title: str
    linear_identifier: str | None
    status: Literal["waiting", "early_start", "merged"]
    reason: str
    contract: str | None
    shared_contracts: list[str]
    evidence_url: str | None


class TaskEligibilityView(SQLModel):
    eligible: bool
    reason: str


class TaskDetailView(SQLModel):
    task: PlanItemView
    owner: PublicMember
    context: ContextPackageView
    claim: ClaimView | None
    reports: list[TaskReportView]
    decisions: list[CoordinationDecisionView]
    reassignment: ReassignmentView | None
    handoff: ReviewHandoffView | None
    dependencies: list[DependencyView]
    eligibility: TaskEligibilityView
    reassessment: ReassessmentView | None
    context_diff: list[ContextDiffItem]
