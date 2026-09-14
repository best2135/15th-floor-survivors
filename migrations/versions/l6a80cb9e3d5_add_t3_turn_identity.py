"""Add T3 turn identity"""

import sqlalchemy as sa
from alembic import op

revision = "l6a80cb9e3d5"
down_revision = "k5f79ba8d2c4"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "promptattempt",
        sa.Column("external_turn_id", sa.String(), nullable=True),
    )


def downgrade():
    op.drop_column("promptattempt", "external_turn_id")
