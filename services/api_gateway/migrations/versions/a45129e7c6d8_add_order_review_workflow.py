"""add order review workflow

Revision ID: a45129e7c6d8
Revises: 7b2f13a9c6d4
Create Date: 2026-09-03 21:00:00.000000

"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a45129e7c6d8"
down_revision: str | None = "7b2f13a9c6d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE order_status ADD VALUE IF NOT EXISTS 'pending_review'")
        op.execute("ALTER TYPE order_status ADD VALUE IF NOT EXISTS 'awaiting_payment'")

    op.alter_column(
        "orders",
        "status",
        server_default=sa.text("'pending_review'"),
    )
    op.alter_column(
        "orders",
        "confirmed_by_user_id",
        new_column_name="accepted_by_user_id",
    )
    op.alter_column(
        "orders",
        "confirmed_at",
        new_column_name="accepted_at",
    )
    op.execute(
        "ALTER INDEX ix_orders_confirmed_by_user_id "
        "RENAME TO ix_orders_accepted_by_user_id",
    )
    op.execute(
        "ALTER TABLE orders RENAME CONSTRAINT "
        "orders_confirmed_by_user_id_fkey TO orders_accepted_by_user_id_fkey",
    )
    op.add_column(
        "payments",
        sa.Column("confirmed_by_user_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "payments_confirmed_by_user_id_fkey",
        "payments",
        "users",
        ["confirmed_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        op.f("ix_payments_confirmed_by_user_id"),
        "payments",
        ["confirmed_by_user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_payments_confirmed_by_user_id"), table_name="payments")
    op.drop_constraint(
        "payments_confirmed_by_user_id_fkey",
        "payments",
        type_="foreignkey",
    )
    op.drop_column("payments", "confirmed_by_user_id")
    op.execute(
        "ALTER TABLE orders RENAME CONSTRAINT "
        "orders_accepted_by_user_id_fkey TO orders_confirmed_by_user_id_fkey",
    )
    op.execute(
        "ALTER INDEX ix_orders_accepted_by_user_id "
        "RENAME TO ix_orders_confirmed_by_user_id",
    )
    op.alter_column(
        "orders",
        "accepted_at",
        new_column_name="confirmed_at",
    )
    op.alter_column(
        "orders",
        "accepted_by_user_id",
        new_column_name="confirmed_by_user_id",
    )
    op.alter_column(
        "orders",
        "status",
        server_default=sa.text("'pending_payment'"),
    )
