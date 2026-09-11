"""Add durable task reassignments"""

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision = "4c1e7a90bd52"
down_revision = "50d8a9b61c42"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "worksession",
        sa.Column(
            "superseded",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.alter_column("worksession", "superseded", server_default=None)
    op.create_table(
        "taskreassignment",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("plan_item_id", sa.Uuid(), nullable=False),
        sa.Column(
            "request_key", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("previous_owner_member_id", sa.Uuid(), nullable=False),
        sa.Column("new_owner_member_id", sa.Uuid(), nullable=False),
        sa.Column("initiated_by_id", sa.Uuid(), nullable=False),
        sa.Column(
            "unfinished_work",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column("state", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column(
            "last_error", sqlmodel.sql.sqltypes.AutoString(), nullable=True
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("attempts >= 0"),
        sa.CheckConstraint(
            "state IN ('pending', 'synced', 'failed', 'uncertain')"
        ),
        sa.ForeignKeyConstraint(["initiated_by_id"], ["member.id"]),
        sa.ForeignKeyConstraint(["new_owner_member_id"], ["member.id"]),
        sa.ForeignKeyConstraint(["plan_item_id"], ["planitem.id"]),
        sa.ForeignKeyConstraint(["previous_owner_member_id"], ["member.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("plan_item_id", "request_key"),
    )
    op.create_index(
        op.f("ix_taskreassignment_plan_item_id"),
        "taskreassignment",
        ["plan_item_id"],
        unique=False,
    )
    op.create_index(
        "uq_taskreassignment_open",
        "taskreassignment",
        ["plan_item_id"],
        unique=True,
        postgresql_where=sa.text("state != 'synced'"),
    )


def downgrade():
    op.drop_index("uq_taskreassignment_open", table_name="taskreassignment")
    op.drop_index(
        op.f("ix_taskreassignment_plan_item_id"),
        table_name="taskreassignment",
    )
    op.drop_table("taskreassignment")
    op.drop_column("worksession", "superseded")
