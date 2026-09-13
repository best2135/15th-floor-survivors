"""Add prompt cancellation delivery state"""

import sqlalchemy as sa
from alembic import op

revision = "g1b35d64f8e0"
down_revision = "f0a24c53e7d9"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint(
        "promptrequest_status_check",
        "promptrequest",
        type_="check",
    )
    op.create_check_constraint(
        "promptrequest_status_check",
        "promptrequest",
        "status IN "
        "('waiting_for_owner', 'approved', 'declined', 'starting', "
        "'running', 'needs_input', 'cancellation_requested', 'completed', "
        "'failed', 'cancelled', 'interrupted')",
    )
    op.add_column(
        "promptrequest",
        sa.Column(
            "cancellation_requested_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.add_column(
        "promptrequest",
        sa.Column(
            "cancellation_delivered_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )


def downgrade():
    op.drop_column("promptrequest", "cancellation_delivered_at")
    op.drop_column("promptrequest", "cancellation_requested_at")
    op.drop_constraint(
        "promptrequest_status_check",
        "promptrequest",
        type_="check",
    )
    op.create_check_constraint(
        "promptrequest_status_check",
        "promptrequest",
        "status IN "
        "('waiting_for_owner', 'approved', 'declined', 'starting', "
        "'running', 'needs_input', 'completed', 'failed', 'cancelled', "
        "'interrupted')",
    )
