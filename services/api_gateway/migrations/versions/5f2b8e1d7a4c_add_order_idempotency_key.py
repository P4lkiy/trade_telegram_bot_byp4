"""add order idempotency key

Revision ID: 5f2b8e1d7a4c
Revises: 640e36d8f7c6
Create Date: 2026-09-01 13:20:00.000000

"""

from collections.abc import Sequence
from uuid import uuid4

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "5f2b8e1d7a4c"
down_revision: str | None = "640e36d8f7c6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column("idempotency_key", sa.Uuid(), nullable=True),
    )

    orders = sa.table(
        "orders",
        sa.column("id", sa.Uuid()),
        sa.column("idempotency_key", sa.Uuid()),
    )
    connection = op.get_bind()
    order_ids = connection.execute(
        sa.select(orders.c.id).where(orders.c.idempotency_key.is_(None)),
    ).scalars()

    for order_id in order_ids:
        connection.execute(
            orders.update()
            .where(orders.c.id == order_id)
            .values(idempotency_key=uuid4()),
        )

    op.alter_column("orders", "idempotency_key", nullable=False)
    op.create_unique_constraint(
        "order_user_id_idempotency_key_unique",
        "orders",
        ["user_id", "idempotency_key"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "order_user_id_idempotency_key_unique",
        "orders",
        type_="unique",
    )
    op.drop_column("orders", "idempotency_key")
