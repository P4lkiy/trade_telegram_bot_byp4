"""add creating payment status

Revision ID: c1139c502f43
Revises: f8c90f0b38b4
Create Date: 2026-09-03 19:00:00.000000

"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c1139c502f43"
down_revision: str | None = "f8c90f0b38b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE payment_status ADD VALUE IF NOT EXISTS 'creating'")

    op.alter_column(
        "payments",
        "status",
        server_default=sa.text("'creating'"),
    )


def downgrade() -> None:
    op.alter_column(
        "payments",
        "status",
        server_default=sa.text("'pending'"),
    )
