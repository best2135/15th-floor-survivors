"""Add curated session promotion"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "h2c46e75a9f1"
down_revision = "g1b35d64f8e0"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "sessionpromotion",
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("promoted_by_id", sa.Uuid(), nullable=False),
        sa.Column("event_ids", postgresql.JSONB(), nullable=False),
        sa.Column("idea_ids", postgresql.JSONB(), nullable=False),
        sa.Column("context", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["promoted_by_id"], ["member.id"]),
        sa.ForeignKeyConstraint(["session_id"], ["collaborationsession.id"]),
        sa.PrimaryKeyConstraint("session_id"),
    )
    op.add_column(
        "planproposal",
        sa.Column("collaboration_session_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_planproposal_collaboration_session_id",
        "planproposal",
        "collaborationsession",
        ["collaboration_session_id"],
        ["id"],
    )


def downgrade():
    op.drop_constraint(
        "fk_planproposal_collaboration_session_id",
        "planproposal",
        type_="foreignkey",
    )
    op.drop_column("planproposal", "collaboration_session_id")
    op.drop_table("sessionpromotion")
