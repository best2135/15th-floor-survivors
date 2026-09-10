"""Persist authentication attempt limits"""

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision = "b621950780cc"
down_revision = "639d5ba5254a"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "authattempt",
        sa.Column("key", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("key"),
    )


def downgrade():
    op.drop_table("authattempt")
