"""Add context reassessments"""

import sqlalchemy as sa
import sqlmodel
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a4f8c2d91e70"
down_revision = "9a72c4e1b6f0"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "reassessment",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("plan_item_id", sa.Uuid(), nullable=False),
        sa.Column(
            "source_key", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "source", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "status", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "summary", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("before_state", postgresql.JSONB(), nullable=False),
        sa.Column("after_state", postgresql.JSONB(), nullable=False),
        sa.Column("changed_fields", postgresql.JSONB(), nullable=False),
        sa.Column("affected_task_ids", postgresql.JSONB(), nullable=False),
        sa.Column("previous_owner_member_id", sa.Uuid(), nullable=False),
        sa.Column("proposed_owner_member_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_by_id", sa.Uuid(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("source IN ('linear', 'decision')"),
        sa.CheckConstraint("status IN ('pending', 'approved')"),
        sa.ForeignKeyConstraint(["approved_by_id"], ["member.id"]),
        sa.ForeignKeyConstraint(["plan_item_id"], ["planitem.id"]),
        sa.ForeignKeyConstraint(["previous_owner_member_id"], ["member.id"]),
        sa.ForeignKeyConstraint(["proposed_owner_member_id"], ["member.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("plan_item_id", "source_key"),
    )
    op.create_index(
        op.f("ix_reassessment_plan_item_id"),
        "reassessment",
        ["plan_item_id"],
        unique=False,
    )
    op.create_index(
        "uq_reassessment_pending_task",
        "reassessment",
        ["plan_item_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.add_column(
        "contextrevision",
        sa.Column("reassessment_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_contextrevision_reassessment_id",
        "contextrevision",
        "reassessment",
        ["reassessment_id"],
        ["id"],
    )
    op.create_index(
        op.f("ix_contextrevision_reassessment_id"),
        "contextrevision",
        ["reassessment_id"],
        unique=False,
    )


def downgrade():
    op.drop_index(
        op.f("ix_contextrevision_reassessment_id"),
        table_name="contextrevision",
    )
    op.drop_constraint(
        "fk_contextrevision_reassessment_id",
        "contextrevision",
        type_="foreignkey",
    )
    op.drop_column("contextrevision", "reassessment_id")
    op.drop_index("uq_reassessment_pending_task", table_name="reassessment")
    op.drop_index(
        op.f("ix_reassessment_plan_item_id"),
        table_name="reassessment",
    )
    op.drop_table("reassessment")
