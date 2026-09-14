"""Add durable prompt attempts"""

import sqlalchemy as sa
from alembic import op

revision = "e9f31b62d4a8"
down_revision = "d8e42a71c5b0"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "promptattempt",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("prompt_request_id", sa.Uuid(), nullable=False),
        sa.Column("environment_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("number > 0"),
        sa.CheckConstraint(
            "status IN "
            "('starting', 'running', 'needs_input', 'completed', 'failed', "
            "'cancelled', 'interrupted')"
        ),
        sa.ForeignKeyConstraint(["environment_id"], ["localenvironment.id"]),
        sa.ForeignKeyConstraint(["prompt_request_id"], ["promptrequest.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("prompt_request_id", "number"),
    )
    op.create_index(
        op.f("ix_promptattempt_prompt_request_id"),
        "promptattempt",
        ["prompt_request_id"],
        unique=False,
    )


def downgrade():
    op.drop_index(
        op.f("ix_promptattempt_prompt_request_id"),
        table_name="promptattempt",
    )
    op.drop_table("promptattempt")
