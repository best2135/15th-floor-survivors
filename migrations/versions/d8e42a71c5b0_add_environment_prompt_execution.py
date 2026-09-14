"""Add environment prompt execution state"""

import sqlalchemy as sa
from alembic import op

revision = "d8e42a71c5b0"
down_revision = "c7b91d4e2a63"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint(
        "sessionevent_kind_check",
        "sessionevent",
        type_="check",
    )
    op.create_check_constraint(
        "sessionevent_kind_check",
        "sessionevent",
        "kind IN "
        "('message', 'prompt_request', 'prompt_status', 'agent_message', "
        "'idea', 'system')",
    )
    op.add_column(
        "promptrequest",
        sa.Column("environment_id", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "promptrequest",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.alter_column("promptrequest", "updated_at", server_default=None)
    op.create_foreign_key(
        "fk_promptrequest_environment_id",
        "promptrequest",
        "localenvironment",
        ["environment_id"],
        ["id"],
    )


def downgrade():
    op.drop_constraint(
        "fk_promptrequest_environment_id",
        "promptrequest",
        type_="foreignkey",
    )
    op.drop_column("promptrequest", "updated_at")
    op.drop_column("promptrequest", "environment_id")
    op.drop_constraint(
        "sessionevent_kind_check",
        "sessionevent",
        type_="check",
    )
    op.create_check_constraint(
        "sessionevent_kind_check",
        "sessionevent",
        "kind IN "
        "('message', 'prompt_request', 'prompt_status', 'idea', 'system')",
    )
