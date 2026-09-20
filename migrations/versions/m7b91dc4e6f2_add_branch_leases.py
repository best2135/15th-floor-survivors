"""Add branch leases"""

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision = "m7b91dc4e6f2"
down_revision = "l6a80cb9e3d5"
branch_labels = None
depends_on = None


OPEN_STATUSES = (
    "'reserved', 'active', 'review', 'needs_attention', 'reassigned'"
)


def upgrade():
    op.create_table(
        "branchlease",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column(
            "repository", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "branch", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "normalized_branch",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column("plan_item_id", sa.Uuid(), nullable=True),
        sa.Column("prompt_request_id", sa.Uuid(), nullable=True),
        sa.Column("owner_member_id", sa.Uuid(), nullable=False),
        sa.Column(
            "reservation_key",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column(
            "confirmation_key",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=True,
        ),
        sa.Column(
            "environment_key",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=True,
        ),
        sa.Column(
            "base_branch", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "base_commit", sqlmodel.sql.sqltypes.AutoString(), nullable=True
        ),
        sa.Column(
            "head_commit", sqlmodel.sql.sqltypes.AutoString(), nullable=True
        ),
        sa.Column("ahead_count", sa.Integer(), nullable=False),
        sa.Column("behind_count", sa.Integer(), nullable=False),
        sa.Column("working_tree_clean", sa.Boolean(), nullable=False),
        sa.Column("run_active", sa.Boolean(), nullable=False),
        sa.Column(
            "status", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "pending_branch",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=True,
        ),
        sa.Column(
            "normalized_pending_branch",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=True,
        ),
        sa.Column("move_requested_by_id", sa.Uuid(), nullable=True),
        sa.Column("move_approved_by_id", sa.Uuid(), nullable=True),
        sa.Column(
            "move_request_key",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=True,
        ),
        sa.Column(
            "last_error", sqlmodel.sql.sqltypes.AutoString(), nullable=True
        ),
        sa.Column("freshness_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("ahead_count >= 0"),
        sa.CheckConstraint("behind_count >= 0"),
        sa.CheckConstraint(
            "(plan_item_id IS NOT NULL)::int + "
            "(prompt_request_id IS NOT NULL)::int = 1"
        ),
        sa.CheckConstraint(
            "status IN ('reserved', 'active', 'review', 'merged', "
            "'needs_attention', 'reassigned', 'abandoned')"
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspace.id"]),
        sa.ForeignKeyConstraint(["plan_item_id"], ["planitem.id"]),
        sa.ForeignKeyConstraint(["prompt_request_id"], ["promptrequest.id"]),
        sa.ForeignKeyConstraint(["owner_member_id"], ["member.id"]),
        sa.ForeignKeyConstraint(["move_requested_by_id"], ["member.id"]),
        sa.ForeignKeyConstraint(["move_approved_by_id"], ["member.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("plan_item_id"),
        sa.UniqueConstraint("prompt_request_id"),
    )
    op.create_index(
        op.f("ix_branchlease_workspace_id"),
        "branchlease",
        ["workspace_id"],
    )
    op.create_index(
        op.f("ix_branchlease_owner_member_id"),
        "branchlease",
        ["owner_member_id"],
    )
    op.create_index(
        "uq_branchlease_open_branch",
        "branchlease",
        ["workspace_id", "repository", "normalized_branch"],
        unique=True,
        postgresql_where=sa.text(f"status IN ({OPEN_STATUSES})"),
    )
    op.create_index(
        "uq_branchlease_pending_branch",
        "branchlease",
        ["workspace_id", "repository", "normalized_pending_branch"],
        unique=True,
        postgresql_where=sa.text(
            "normalized_pending_branch IS NOT NULL AND "
            f"status IN ({OPEN_STATUSES})"
        ),
    )


def downgrade():
    op.drop_index("uq_branchlease_pending_branch", table_name="branchlease")
    op.drop_index("uq_branchlease_open_branch", table_name="branchlease")
    op.drop_index(
        op.f("ix_branchlease_owner_member_id"), table_name="branchlease"
    )
    op.drop_index(
        op.f("ix_branchlease_workspace_id"), table_name="branchlease"
    )
    op.drop_table("branchlease")
