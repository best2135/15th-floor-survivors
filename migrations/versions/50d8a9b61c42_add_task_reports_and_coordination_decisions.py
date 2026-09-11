"""Add task reports and coordination decisions"""

import sqlalchemy as sa
import sqlmodel
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "50d8a9b61c42"
down_revision = "7e4c9a21d6b3"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "taskreport",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("claim_id", sa.Uuid(), nullable=False),
        sa.Column("context_revision_id", sa.Uuid(), nullable=False),
        sa.Column(
            "report_key", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("kind", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column(
            "blocker_kind",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=True,
        ),
        sa.Column(
            "summary", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("changed_files", postgresql.JSONB(), nullable=False),
        sa.Column("contracts", postgresql.JSONB(), nullable=False),
        sa.Column("evidence", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('progress', 'blocker')"),
        sa.CheckConstraint(
            "blocker_kind IS NULL OR blocker_kind IN "
            "('implementation', 'scope', 'contract')"
        ),
        sa.ForeignKeyConstraint(["claim_id"], ["taskclaim.id"]),
        sa.ForeignKeyConstraint(
            ["context_revision_id"], ["contextrevision.id"]
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("claim_id", "report_key"),
    )
    op.create_index(
        op.f("ix_taskreport_claim_id"),
        "taskreport",
        ["claim_id"],
        unique=False,
    )
    op.create_table(
        "coordinationdecision",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column(
            "status", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("affected_task_ids", postgresql.JSONB(), nullable=False),
        sa.Column(
            "resolution", sqlmodel.sql.sqltypes.AutoString(), nullable=True
        ),
        sa.Column("resolved_by_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('scope', 'contract')"),
        sa.CheckConstraint("status IN ('open', 'resolved')"),
        sa.ForeignKeyConstraint(["report_id"], ["taskreport.id"]),
        sa.ForeignKeyConstraint(["resolved_by_id"], ["member.id"]),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspace.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("report_id"),
    )
    op.create_index(
        op.f("ix_coordinationdecision_workspace_id"),
        "coordinationdecision",
        ["workspace_id"],
        unique=False,
    )


def downgrade():
    op.drop_index(
        op.f("ix_coordinationdecision_workspace_id"),
        table_name="coordinationdecision",
    )
    op.drop_table("coordinationdecision")
    op.drop_index(op.f("ix_taskreport_claim_id"), table_name="taskreport")
    op.drop_table("taskreport")
