"""Create workspace and authentication tables"""

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision = "b922f9cdf336"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "workspace",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.CheckConstraint("id = 1"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "member",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("name", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("email", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column(
            "password_hash", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("role", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("joined_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("role IN ('coordinator', 'member')"),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspace.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_member_email"), "member", ["email"], unique=True)
    op.create_table(
        "loginsession",
        sa.Column(
            "token_hash", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["member_id"],
            ["member.id"],
        ),
        sa.PrimaryKeyConstraint("token_hash"),
    )
    op.create_index(
        op.f("ix_loginsession_member_id"),
        "loginsession",
        ["member_id"],
        unique=False,
    )


def downgrade():
    op.drop_index(op.f("ix_loginsession_member_id"), table_name="loginsession")
    op.drop_table("loginsession")
    op.drop_index(op.f("ix_member_email"), table_name="member")
    op.drop_table("member")
    op.drop_table("workspace")
