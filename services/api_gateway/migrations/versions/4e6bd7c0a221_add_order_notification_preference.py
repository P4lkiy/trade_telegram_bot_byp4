"""add order notification preference

Revision ID: 4e6bd7c0a221
Revises: 36c1bcaa2b0a
Create Date: 2026-09-05 11:45:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision: str = "4e6bd7c0a221"
down_revision: str | None = "36c1bcaa2b0a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "order_notifications_enabled",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "order_notifications_enabled")
