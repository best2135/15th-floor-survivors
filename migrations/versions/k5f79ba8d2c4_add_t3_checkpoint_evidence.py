"""Add T3 checkpoint evidence"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "k5f79ba8d2c4"
down_revision = "j4e68a97c1b3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "promptattempt",
        sa.Column(
            "changed_files",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.alter_column("promptattempt", "changed_files", server_default=None)
    op.add_column(
        "promptattempt",
        sa.Column("checkpoint_ref", sa.String(), nullable=True),
    )


def downgrade():
    op.drop_column("promptattempt", "checkpoint_ref")
    op.drop_column("promptattempt", "changed_files")
