from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import EmailStr, StringConstraints
from sqlalchemy import CheckConstraint, Column, DateTime
from sqlmodel import Field, SQLModel
from sqlmodel._compat import SQLModelConfig

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]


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
    last_reported_at: datetime = Field(
        default_factory=now,
        sa_column=Column(DateTime(timezone=True), nullable=False),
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
