"""Add scoped agent connections and work sessions"""

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision = "ee0411b7002c"
down_revision = "50d24f540ec2"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "agentcredential",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column(
            "token_hash", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["member_id"],
            ["member.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index(
        op.f("ix_agentcredential_member_id"),
        "agentcredential",
        ["member_id"],
        unique=False,
    )
    op.create_table(
        "worksession",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("credential_id", sa.Uuid(), nullable=False),
        sa.Column("label", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column(
            "summary", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "last_reported_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["credential_id"],
            ["agentcredential.id"],
        ),
        sa.ForeignKeyConstraint(
            ["member_id"],
            ["member.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_worksession_member_id"),
        "worksession",
        ["member_id"],
        unique=False,
    )


def downgrade():
    op.drop_index(op.f("ix_worksession_member_id"), table_name="worksession")
    op.drop_table("worksession")
    op.drop_index(
        op.f("ix_agentcredential_member_id"), table_name="agentcredential"
    )
    op.drop_table("agentcredential")
