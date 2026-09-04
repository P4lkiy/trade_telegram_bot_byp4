"""add notification outbox lease

Revision ID: f4d1a72c9e35
Revises: e2b7c84d19f5
Create Date: 2026-09-03 23:30:00.000000

"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "f4d1a72c9e35"
down_revision: str | None = "e2b7c84d19f5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "notification_outbox",
        sa.Column("lease_id", sa.Uuid(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("notification_outbox", "lease_id")
