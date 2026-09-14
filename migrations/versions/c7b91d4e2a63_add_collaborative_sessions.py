"""Add collaborative sessions, prompts, and ideas"""

import sqlalchemy as sa
import sqlmodel
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c7b91d4e2a63"
down_revision = "a4f8c2d91e70"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "localenvironment",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column(
            "token_hash", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "token_ciphertext",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column("label", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column(
            "platform", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("capabilities", postgresql.JSONB(), nullable=False),
        sa.Column("usage_sharing", sa.Boolean(), nullable=False),
        sa.Column("session_remaining", sa.Float(), nullable=True),
        sa.Column(
            "session_resets_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column("weekly_remaining", sa.Float(), nullable=True),
        sa.Column(
            "weekly_resets_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column(
            "usage_checked_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked", sa.Boolean(), nullable=False),
        sa.CheckConstraint("platform IN ('windows', 'linux')"),
        sa.CheckConstraint(
            "session_remaining IS NULL OR "
            "(session_remaining >= 0 AND session_remaining <= 100)"
        ),
        sa.CheckConstraint(
            "weekly_remaining IS NULL OR "
            "(weekly_remaining >= 0 AND weekly_remaining <= 100)"
        ),
        sa.ForeignKeyConstraint(["member_id"], ["member.id"]),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspace.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index(
        op.f("ix_localenvironment_member_id"),
        "localenvironment",
        ["member_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_localenvironment_workspace_id"),
        "localenvironment",
        ["workspace_id"],
        unique=False,
    )
    op.create_table(
        "environmentpairing",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column(
            "code_hash", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("environment_id", sa.Uuid(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["environment_id"], ["localenvironment.id"]),
        sa.ForeignKeyConstraint(["member_id"], ["member.id"]),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspace.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code_hash"),
    )
    op.create_index(
        op.f("ix_environmentpairing_member_id"),
        "environmentpairing",
        ["member_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_environmentpairing_workspace_id"),
        "environmentpairing",
        ["workspace_id"],
        unique=False,
    )
    op.create_table(
        "collaborationsession",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column(
            "session_key", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("title", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column(
            "workflow", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "permission_mode",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column(
            "status", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("created_by_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("workflow IN ('prompt', 'structured')"),
        sa.CheckConstraint(
            "permission_mode IN ('read_only', 'workspace_write')"
        ),
        sa.CheckConstraint("status IN ('active', 'archived')"),
        sa.ForeignKeyConstraint(["created_by_id"], ["member.id"]),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspace.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "session_key"),
    )
    op.create_index(
        op.f("ix_collaborationsession_workspace_id"),
        "collaborationsession",
        ["workspace_id"],
        unique=False,
    )
    op.create_table(
        "sessionparticipant",
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["session_id"], ["collaborationsession.id"]),
        sa.ForeignKeyConstraint(["member_id"], ["member.id"]),
        sa.PrimaryKeyConstraint("session_id", "member_id"),
    )
    op.create_table(
        "sessionevent",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column(
            "event_key", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("kind", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("author_member_id", sa.Uuid(), nullable=True),
        sa.Column("body", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("sequence > 0"),
        sa.CheckConstraint(
            "kind IN "
            "('message', 'prompt_request', 'prompt_status', 'idea', 'system')"
        ),
        sa.ForeignKeyConstraint(["author_member_id"], ["member.id"]),
        sa.ForeignKeyConstraint(["session_id"], ["collaborationsession.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id", "event_key"),
        sa.UniqueConstraint("session_id", "sequence"),
    )
    op.create_index(
        op.f("ix_sessionevent_session_id"),
        "sessionevent",
        ["session_id"],
        unique=False,
    )
    op.create_table(
        "promptrequest",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column(
            "request_key", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("requester_member_id", sa.Uuid(), nullable=False),
        sa.Column("target_member_id", sa.Uuid(), nullable=False),
        sa.Column(
            "prompt", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "permission_mode",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column(
            "status", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "permission_mode IN ('read_only', 'workspace_write')"
        ),
        sa.CheckConstraint(
            "status IN "
            "('waiting_for_owner', 'approved', 'declined', 'starting', "
            "'running', 'needs_input', 'completed', 'failed', 'cancelled', "
            "'interrupted')"
        ),
        sa.ForeignKeyConstraint(["requester_member_id"], ["member.id"]),
        sa.ForeignKeyConstraint(["session_id"], ["collaborationsession.id"]),
        sa.ForeignKeyConstraint(["target_member_id"], ["member.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id", "request_key"),
    )
    op.create_index(
        op.f("ix_promptrequest_session_id"),
        "promptrequest",
        ["session_id"],
        unique=False,
    )
    op.create_table(
        "idea",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column(
            "idea_key", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("author_member_id", sa.Uuid(), nullable=False),
        sa.Column("title", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("body", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column(
            "status", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('draft', 'accepted', 'rejected')"),
        sa.ForeignKeyConstraint(["author_member_id"], ["member.id"]),
        sa.ForeignKeyConstraint(["session_id"], ["collaborationsession.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id", "idea_key"),
    )
    op.create_index(
        op.f("ix_idea_session_id"),
        "idea",
        ["session_id"],
        unique=False,
    )


def downgrade():
    op.drop_index(op.f("ix_idea_session_id"), table_name="idea")
    op.drop_table("idea")
    op.drop_index(
        op.f("ix_promptrequest_session_id"), table_name="promptrequest"
    )
    op.drop_table("promptrequest")
    op.drop_index(
        op.f("ix_sessionevent_session_id"), table_name="sessionevent"
    )
    op.drop_table("sessionevent")
    op.drop_table("sessionparticipant")
    op.drop_index(
        op.f("ix_collaborationsession_workspace_id"),
        table_name="collaborationsession",
    )
    op.drop_table("collaborationsession")
    op.drop_index(
        op.f("ix_environmentpairing_workspace_id"),
        table_name="environmentpairing",
    )
    op.drop_index(
        op.f("ix_environmentpairing_member_id"),
        table_name="environmentpairing",
    )
    op.drop_table("environmentpairing")
    op.drop_index(
        op.f("ix_localenvironment_workspace_id"),
        table_name="localenvironment",
    )
    op.drop_index(
        op.f("ix_localenvironment_member_id"),
        table_name="localenvironment",
    )
    op.drop_table("localenvironment")
