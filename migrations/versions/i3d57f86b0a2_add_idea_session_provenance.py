"""Add idea session provenance"""

import sqlalchemy as sa
from alembic import op

revision = "i3d57f86b0a2"
down_revision = "h2c46e75a9f1"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "idea",
        sa.Column(
            "revision", sa.Integer(), server_default="1", nullable=False
        ),
    )
    op.alter_column("idea", "revision", server_default=None)
    op.add_column(
        "collaborationsession",
        sa.Column("source_idea_id", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "collaborationsession",
        sa.Column("source_idea_revision", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "fk_collaboration_session_source_idea_id",
        "collaborationsession",
        "idea",
        ["source_idea_id"],
        ["id"],
    )
    op.create_check_constraint(
        "ck_collaboration_session_source_idea_revision",
        "collaborationsession",
        "(source_idea_id IS NULL AND source_idea_revision IS NULL) OR "
        "(source_idea_id IS NOT NULL AND source_idea_revision > 0)",
    )


def downgrade():
    op.drop_constraint(
        "ck_collaboration_session_source_idea_revision",
        "collaborationsession",
        type_="check",
    )
    op.drop_constraint(
        "fk_collaboration_session_source_idea_id",
        "collaborationsession",
        type_="foreignkey",
    )
    op.drop_column("collaborationsession", "source_idea_revision")
    op.drop_column("collaborationsession", "source_idea_id")
    op.drop_column("idea", "revision")
