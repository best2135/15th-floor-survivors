"""Add T3 prompt attempts"""

import sqlalchemy as sa
from alembic import op

revision = "j4e68a97c1b3"
down_revision = "i3d57f86b0a2"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("promptattempt", "environment_id", nullable=True)
    op.add_column(
        "promptattempt",
        sa.Column(
            "backend",
            sa.String(),
            server_default="legacy",
            nullable=False,
        ),
    )
    op.alter_column("promptattempt", "backend", server_default=None)
    op.add_column(
        "promptattempt",
        sa.Column("start_key", sa.String(), nullable=True),
    )
    op.create_check_constraint(
        "ck_prompt_attempt_backend",
        "promptattempt",
        "backend IN ('legacy', 't3')",
    )
    op.create_check_constraint(
        "ck_prompt_attempt_executor",
        "promptattempt",
        "(backend = 'legacy' AND environment_id IS NOT NULL "
        "AND start_key IS NULL) OR "
        "(backend = 't3' AND environment_id IS NULL "
        "AND start_key IS NOT NULL)",
    )
    op.create_unique_constraint(
        "uq_prompt_attempt_start_key",
        "promptattempt",
        ["prompt_request_id", "start_key"],
    )


def downgrade():
    op.drop_constraint(
        "uq_prompt_attempt_start_key",
        "promptattempt",
        type_="unique",
    )
    op.drop_constraint(
        "ck_prompt_attempt_executor",
        "promptattempt",
        type_="check",
    )
    op.drop_constraint(
        "ck_prompt_attempt_backend",
        "promptattempt",
        type_="check",
    )
    op.execute("DELETE FROM promptattempt WHERE backend = 't3'")
    op.drop_column("promptattempt", "start_key")
    op.drop_column("promptattempt", "backend")
    op.alter_column("promptattempt", "environment_id", nullable=False)
