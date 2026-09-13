"""Add dependency synchronization and early-start authorization"""

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision = "9a72c4e1b6f0"
down_revision = "861b4d2f0a73"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "dependencysyncoperation",
        sa.Column("plan_item_id", sa.Uuid(), nullable=False),
        sa.Column("prerequisite_plan_item_id", sa.Uuid(), nullable=False),
        sa.Column(
            "linear_relation_id",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=True,
        ),
        sa.Column("state", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "last_error", sqlmodel.sql.sqltypes.AutoString(), nullable=True
        ),
        sa.CheckConstraint("attempts >= 0"),
        sa.CheckConstraint(
            "state IN "
            "('pending', 'running', 'succeeded', 'failed', 'uncertain')"
        ),
        sa.ForeignKeyConstraint(["plan_item_id"], ["planitem.id"]),
        sa.ForeignKeyConstraint(
            ["prerequisite_plan_item_id"], ["planitem.id"]
        ),
        sa.PrimaryKeyConstraint("plan_item_id", "prerequisite_plan_item_id"),
    )
    op.create_table(
        "earlystartauthorization",
        sa.Column("plan_item_id", sa.Uuid(), nullable=False),
        sa.Column("prerequisite_plan_item_id", sa.Uuid(), nullable=False),
        sa.Column(
            "contract", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("authorized_by_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["authorized_by_id"], ["member.id"]),
        sa.ForeignKeyConstraint(["plan_item_id"], ["planitem.id"]),
        sa.ForeignKeyConstraint(
            ["prerequisite_plan_item_id"], ["planitem.id"]
        ),
        sa.PrimaryKeyConstraint("plan_item_id", "prerequisite_plan_item_id"),
    )


def downgrade():
    op.drop_table("earlystartauthorization")
    op.drop_table("dependencysyncoperation")
