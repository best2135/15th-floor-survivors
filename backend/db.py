from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import UUID, uuid4

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import CheckConstraint, Column, DateTime
from sqlmodel import Field, Session, SQLModel, create_engine


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str
    setup_key: SecretStr = SecretStr("")
    allowed_origins: list[str] = ["http://localhost:5173"]
    secure_cookies: bool = True


settings = Settings()
engine = create_engine(settings.database_url, pool_pre_ping=True)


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
        default_factory=now, sa_column=Column(DateTime(timezone=True), nullable=False)
    )


class LoginSession(SQLModel, table=True):
    token_hash: str = Field(primary_key=True)
    member_id: UUID = Field(foreign_key="member.id", index=True)
    expires_at: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False))


def get_db() -> Iterator[Session]:
    with Session(engine) as session:
        yield session


class Invitation(SQLModel, table=True):
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    workspace_id: int = Field(default=1, foreign_key="workspace.id")
    email: str = Field(index=True)
    token_hash: str = Field(unique=True)
    expires_at: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False))
    used: bool = False


class AuthAttempt(SQLModel, table=True):
    key: str = Field(primary_key=True)
    started_at: datetime = Field(
        default_factory=now, sa_column=Column(DateTime(timezone=True), nullable=False)
    )
    count: int = 0
