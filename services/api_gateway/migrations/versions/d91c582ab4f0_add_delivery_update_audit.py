"""add delivery update audit

Revision ID: d91c582ab4f0
Revises: a45129e7c6d8
Create Date: 2026-09-03 22:00:00.000000

"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "d91c582ab4f0"
down_revision: str | None = "a45129e7c6d8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "deliveries",
        sa.Column("updated_by_user_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "deliveries_updated_by_user_id_fkey",
        "deliveries",
        "users",
        ["updated_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        op.f("ix_deliveries_updated_by_user_id"),
        "deliveries",
        ["updated_by_user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_deliveries_updated_by_user_id"), table_name="deliveries")
    op.drop_constraint(
        "deliveries_updated_by_user_id_fkey",
        "deliveries",
        type_="foreignkey",
    )
    op.drop_column("deliveries", "updated_by_user_id")
