"""Add context revisions and task claims"""

from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
import sqlmodel
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "7e4c9a21d6b3"
down_revision = "3d1f2a8b6c90"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "contextrevision",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("plan_item_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("source_plan_revision", sa.Integer(), nullable=False),
        sa.Column("approved_spec", postgresql.JSONB(), nullable=False),
        sa.Column("acceptance_criteria", postgresql.JSONB(), nullable=False),
        sa.Column(
            "context", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("contracts", postgresql.JSONB(), nullable=False),
        sa.Column("dependencies", postgresql.JSONB(), nullable=False),
        sa.Column("upstream_evidence", postgresql.JSONB(), nullable=False),
        sa.Column("blockers", postgresql.JSONB(), nullable=False),
        sa.Column("valid", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("revision > 0"),
        sa.CheckConstraint("source_plan_revision > 0"),
        sa.ForeignKeyConstraint(["plan_item_id"], ["planitem.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("plan_item_id", "revision"),
    )
    op.create_index(
        op.f("ix_contextrevision_plan_item_id"),
        "contextrevision",
        ["plan_item_id"],
        unique=False,
    )
    op.create_table(
        "taskclaim",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("plan_item_id", sa.Uuid(), nullable=False),
        sa.Column("work_session_id", sa.Uuid(), nullable=False),
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("context_revision_id", sa.Uuid(), nullable=False),
        sa.Column(
            "acknowledged_context_revision_id", sa.Uuid(), nullable=True
        ),
        sa.Column(
            "branch", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "worktree", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "status", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "acknowledged_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.CheckConstraint("status IN ('active', 'released', 'invalidated')"),
        sa.ForeignKeyConstraint(
            ["acknowledged_context_revision_id"], ["contextrevision.id"]
        ),
        sa.ForeignKeyConstraint(
            ["context_revision_id"], ["contextrevision.id"]
        ),
        sa.ForeignKeyConstraint(["member_id"], ["member.id"]),
        sa.ForeignKeyConstraint(["plan_item_id"], ["planitem.id"]),
        sa.ForeignKeyConstraint(["work_session_id"], ["worksession.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_taskclaim_member_id"),
        "taskclaim",
        ["member_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_taskclaim_plan_item_id"),
        "taskclaim",
        ["plan_item_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_taskclaim_work_session_id"),
        "taskclaim",
        ["work_session_id"],
        unique=False,
    )
    op.create_index(
        "uq_taskclaim_active_session",
        "taskclaim",
        ["work_session_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_index(
        "uq_taskclaim_active_task",
        "taskclaim",
        ["plan_item_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )

    rows = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT pi.id AS plan_item_id, pp.revision AS plan_revision, "
                "pp.title AS plan_title, pi.description, "
                "pi.acceptance_criteria, pi.context, pi.contracts, "
                "pi.dependencies "
                "FROM planitem pi JOIN planproposal pp "
                "ON pp.id = pi.proposal_id WHERE pp.status = 'approved'"
            )
        )
        .mappings()
    )
    contexts = sa.table(
        "contextrevision",
        sa.column("id", sa.Uuid()),
        sa.column("plan_item_id", sa.Uuid()),
        sa.column("revision", sa.Integer()),
        sa.column("source_plan_revision", sa.Integer()),
        sa.column("approved_spec", postgresql.JSONB()),
        sa.column("acceptance_criteria", postgresql.JSONB()),
        sa.column("context", sqlmodel.sql.sqltypes.AutoString()),
        sa.column("contracts", postgresql.JSONB()),
        sa.column("dependencies", postgresql.JSONB()),
        sa.column("upstream_evidence", postgresql.JSONB()),
        sa.column("blockers", postgresql.JSONB()),
        sa.column("valid", sa.Boolean()),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    op.bulk_insert(
        contexts,
        [
            {
                "id": uuid4(),
                "plan_item_id": row["plan_item_id"],
                "revision": 1,
                "source_plan_revision": row["plan_revision"],
                "approved_spec": {
                    "title": row["plan_title"],
                    "task_description": row["description"],
                },
                "acceptance_criteria": row["acceptance_criteria"],
                "context": row["context"],
                "contracts": row["contracts"],
                "dependencies": row["dependencies"],
                "upstream_evidence": [],
                "blockers": [],
                "valid": True,
                "created_at": datetime.now(UTC),
            }
            for row in rows
        ],
    )


def downgrade():
    op.drop_index("uq_taskclaim_active_task", table_name="taskclaim")
    op.drop_index("uq_taskclaim_active_session", table_name="taskclaim")
    op.drop_index(op.f("ix_taskclaim_work_session_id"), table_name="taskclaim")
    op.drop_index(op.f("ix_taskclaim_plan_item_id"), table_name="taskclaim")
    op.drop_index(op.f("ix_taskclaim_member_id"), table_name="taskclaim")
    op.drop_table("taskclaim")
    op.drop_index(
        op.f("ix_contextrevision_plan_item_id"),
        table_name="contextrevision",
    )
    op.drop_table("contextrevision")
