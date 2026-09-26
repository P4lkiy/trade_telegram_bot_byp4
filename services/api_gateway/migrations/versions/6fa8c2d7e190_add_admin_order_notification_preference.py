"""add admin order notification preference

Revision ID: 6fa8c2d7e190
Revises: 4e6bd7c0a221
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "6fa8c2d7e190"
down_revision: str | None = "4e6bd7c0a221"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "admin_order_notifications_enabled",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "admin_order_notifications_enabled")
