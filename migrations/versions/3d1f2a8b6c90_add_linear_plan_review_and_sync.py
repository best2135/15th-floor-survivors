"""Add Linear plan review and durable issue sync"""

import sqlalchemy as sa
import sqlmodel
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "3d1f2a8b6c90"
down_revision = "ee0411b7002c"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "linearconnection",
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column(
            "team_id", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "team_name", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "api_key_ciphertext",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column("connected_by_id", sa.Uuid(), nullable=False),
        sa.Column("connected_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["connected_by_id"], ["member.id"]),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspace.id"]),
        sa.PrimaryKeyConstraint("workspace_id"),
    )
    op.create_table(
        "linearmembermapping",
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column(
            "linear_user_id",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column(
            "linear_name", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "linear_email", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.ForeignKeyConstraint(["member_id"], ["member.id"]),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspace.id"]),
        sa.PrimaryKeyConstraint("member_id"),
        sa.UniqueConstraint("workspace_id", "linear_user_id"),
    )
    op.create_index(
        op.f("ix_linearmembermapping_workspace_id"),
        "linearmembermapping",
        ["workspace_id"],
        unique=False,
    )
    op.create_table(
        "planproposal",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column(
            "submission_key",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column("title", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column(
            "status", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("approved_revision", sa.Integer(), nullable=True),
        sa.Column("submitted_by_id", sa.Uuid(), nullable=False),
        sa.Column("approved_by_id", sa.Uuid(), nullable=True),
        sa.Column(
            "sync_state", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "sync_error", sqlmodel.sql.sqltypes.AutoString(), nullable=True
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "approved_revision IS NULL OR approved_revision > 0"
        ),
        sa.CheckConstraint("revision > 0"),
        sa.CheckConstraint("status IN ('draft', 'approved')"),
        sa.CheckConstraint(
            "sync_state IN ('not_started', 'pending', 'syncing', "
            "'synced', 'failed', 'uncertain')"
        ),
        sa.ForeignKeyConstraint(["approved_by_id"], ["member.id"]),
        sa.ForeignKeyConstraint(["submitted_by_id"], ["member.id"]),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspace.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "submission_key"),
    )
    op.create_index(
        op.f("ix_planproposal_workspace_id"),
        "planproposal",
        ["workspace_id"],
        unique=False,
    )
    op.create_table(
        "planitem",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("proposal_id", sa.Uuid(), nullable=False),
        sa.Column("key", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("title", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column(
            "description", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("acceptance_criteria", postgresql.JSONB(), nullable=False),
        sa.Column("suggested_owner_member_id", sa.Uuid(), nullable=False),
        sa.Column(
            "owner_rationale",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column(
            "context", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("contracts", postgresql.JSONB(), nullable=False),
        sa.Column("dependencies", postgresql.JSONB(), nullable=False),
        sa.Column(
            "linear_issue_id",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=True,
        ),
        sa.Column(
            "linear_identifier",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=True,
        ),
        sa.Column(
            "linear_url", sqlmodel.sql.sqltypes.AutoString(), nullable=True
        ),
        sa.ForeignKeyConstraint(["proposal_id"], ["planproposal.id"]),
        sa.ForeignKeyConstraint(["suggested_owner_member_id"], ["member.id"]),
        sa.CheckConstraint("position >= 0"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("linear_issue_id"),
        sa.UniqueConstraint("proposal_id", "key"),
    )
    op.create_index(
        op.f("ix_planitem_proposal_id"),
        "planitem",
        ["proposal_id"],
        unique=False,
    )
    op.create_table(
        "syncoperation",
        sa.Column("plan_item_id", sa.Uuid(), nullable=False),
        sa.Column("state", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "last_error", sqlmodel.sql.sqltypes.AutoString(), nullable=True
        ),
        sa.CheckConstraint(
            "state IN ('pending', 'running', 'succeeded', 'failed', "
            "'uncertain')"
        ),
        sa.CheckConstraint("attempts >= 0"),
        sa.ForeignKeyConstraint(["plan_item_id"], ["planitem.id"]),
        sa.PrimaryKeyConstraint("plan_item_id"),
    )


def downgrade():
    op.drop_table("syncoperation")
    op.drop_index(op.f("ix_planitem_proposal_id"), table_name="planitem")
    op.drop_table("planitem")
    op.drop_index(
        op.f("ix_planproposal_workspace_id"), table_name="planproposal"
    )
    op.drop_table("planproposal")
    op.drop_index(
        op.f("ix_linearmembermapping_workspace_id"),
        table_name="linearmembermapping",
    )
    op.drop_table("linearmembermapping")
    op.drop_table("linearconnection")
