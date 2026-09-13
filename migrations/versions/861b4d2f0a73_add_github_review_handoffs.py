"""Add GitHub connections and review handoffs"""

import sqlalchemy as sa
import sqlmodel
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "861b4d2f0a73"
down_revision = "4c1e7a90bd52"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "githubconnection",
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column(
            "repository_id", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "repository", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "repository_url",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column(
            "default_branch",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column("required_checks", postgresql.JSONB(), nullable=False),
        sa.Column("required_checks_known", sa.Boolean(), nullable=False),
        sa.Column(
            "token_ciphertext",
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
        "githubmembermapping",
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column(
            "github_user_id",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column(
            "github_login", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.ForeignKeyConstraint(["member_id"], ["member.id"]),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspace.id"]),
        sa.PrimaryKeyConstraint("member_id"),
        sa.UniqueConstraint("workspace_id", "github_user_id"),
    )
    op.create_index(
        op.f("ix_githubmembermapping_workspace_id"),
        "githubmembermapping",
        ["workspace_id"],
        unique=False,
    )
    op.create_table(
        "reviewhandoff",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("claim_id", sa.Uuid(), nullable=False),
        sa.Column("context_revision_id", sa.Uuid(), nullable=False),
        sa.Column(
            "repository_id", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "pull_request_id",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column("pull_number", sa.Integer(), nullable=False),
        sa.Column(
            "pull_request_url",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column(
            "base_branch", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "head_branch", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "head_sha", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column(
            "status", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("verification_evidence", postgresql.JSONB(), nullable=False),
        sa.Column("checks", postgresql.JSONB(), nullable=False),
        sa.Column("peer_review", postgresql.JSONB(), nullable=True),
        sa.Column(
            "policy_status", sqlmodel.sql.sqltypes.AutoString(), nullable=False
        ),
        sa.Column("policy_violations", postgresql.JSONB(), nullable=False),
        sa.Column(
            "merge_commit_sha",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=True,
        ),
        sa.Column(
            "linear_sync_state",
            sqlmodel.sql.sqltypes.AutoString(),
            nullable=False,
        ),
        sa.Column(
            "last_error", sqlmodel.sql.sqltypes.AutoString(), nullable=True
        ),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("refreshed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("merged_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("pull_number > 0"),
        sa.CheckConstraint("status IN ('awaiting_review', 'merged')"),
        sa.CheckConstraint(
            "policy_status IN ('pending', 'compliant', 'violation')"
        ),
        sa.CheckConstraint(
            "linear_sync_state IN "
            "('not_started', 'pending', 'synced', 'failed', 'uncertain')"
        ),
        sa.ForeignKeyConstraint(["claim_id"], ["taskclaim.id"]),
        sa.ForeignKeyConstraint(
            ["context_revision_id"], ["contextrevision.id"]
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("claim_id"),
        sa.UniqueConstraint("repository_id", "pull_request_id"),
    )


def downgrade():
    op.drop_table("reviewhandoff")
    op.drop_index(
        op.f("ix_githubmembermapping_workspace_id"),
        table_name="githubmembermapping",
    )
    op.drop_table("githubmembermapping")
    op.drop_table("githubconnection")
