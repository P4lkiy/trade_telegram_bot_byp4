"""add cash order payment method

Revision ID: 7b2f13a9c6d4
Revises: c1139c502f43
Create Date: 2026-09-03 20:00:00.000000

"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "7b2f13a9c6d4"
down_revision: str | None = "c1139c502f43"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute(
            "ALTER TYPE order_status "
            "ADD VALUE IF NOT EXISTS 'awaiting_cash_confirmation'"
        )

    op.execute("CREATE TYPE order_payment_method AS ENUM ('cash', 'crypto')")
    op.add_column(
        "orders",
        sa.Column(
            "payment_method",
            sa.Enum("cash", "crypto", name="order_payment_method"),
            server_default="crypto",
            nullable=False,
        ),
    )
    op.add_column(
        "orders",
        sa.Column("canceled_by_user_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "orders_canceled_by_user_id_fkey",
        "orders",
        "users",
        ["canceled_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        op.f("ix_orders_canceled_by_user_id"),
        "orders",
        ["canceled_by_user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_orders_canceled_by_user_id"), table_name="orders")
    op.drop_constraint(
        "orders_canceled_by_user_id_fkey",
        "orders",
        type_="foreignkey",
    )
    op.drop_column("orders", "canceled_by_user_id")
    op.drop_column("orders", "payment_method")
    op.execute("DROP TYPE order_payment_method")
