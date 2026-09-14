"""Add agent permission requests"""

import sqlalchemy as sa
from alembic import op

revision = "f0a24c53e7d9"
down_revision = "e9f31b62d4a8"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint(
        "sessionevent_kind_check",
        "sessionevent",
        type_="check",
    )
    op.create_check_constraint(
        "sessionevent_kind_check",
        "sessionevent",
        "kind IN "
        "('message', 'prompt_request', 'prompt_status', 'agent_message', "
        "'permission_request', 'idea', 'system')",
    )
    op.create_table(
        "agentpermissionrequest",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("prompt_attempt_id", sa.Uuid(), nullable=False),
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("request_key", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("summary", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('command', 'file_change')"),
        sa.CheckConstraint("status IN ('waiting', 'approved', 'declined')"),
        sa.ForeignKeyConstraint(["environment_id"], ["localenvironment.id"]),
        sa.ForeignKeyConstraint(["prompt_attempt_id"], ["promptattempt.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("prompt_attempt_id", "request_key"),
    )
    op.create_index(
        op.f("ix_agentpermissionrequest_prompt_attempt_id"),
        "agentpermissionrequest",
        ["prompt_attempt_id"],
        unique=False,
    )


def downgrade():
    op.drop_index(
        op.f("ix_agentpermissionrequest_prompt_attempt_id"),
        table_name="agentpermissionrequest",
    )
    op.drop_table("agentpermissionrequest")
    op.drop_constraint(
        "sessionevent_kind_check",
        "sessionevent",
        type_="check",
    )
    op.create_check_constraint(
        "sessionevent_kind_check",
        "sessionevent",
        "kind IN "
        "('message', 'prompt_request', 'prompt_status', 'agent_message', "
        "'idea', 'system')",
    )
