"""create inventory movements

Revision ID: dc1e8ba2b546
Revises: b5d9c4e1a7f2
Create Date: 2026-09-04 08:58:08.341911

"""

from collections.abc import Sequence
from uuid import uuid4

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "dc1e8ba2b546"
down_revision: str | None = "b5d9c4e1a7f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


inventory_movement_type = postgresql.ENUM(
    "opening_balance",
    "initial_stock",
    "adjustment",
    "reserved",
    "reservation_released",
    "sold",
    "returned",
    name="inventory_movement_type",
    create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    inventory_movement_type.create(bind, checkfirst=True)

    op.create_table(
        "inventory_movements",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("product_variant_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.Column("payment_id", sa.Uuid(), nullable=True),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("movement_type", inventory_movement_type, nullable=False),
        sa.Column("stock_quantity_delta", sa.Integer(), nullable=False),
        sa.Column("reserved_quantity_delta", sa.Integer(), nullable=False),
        sa.Column("stock_quantity_after", sa.Integer(), nullable=False),
        sa.Column("reserved_quantity_after", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=256), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "reason IS NULL OR length(reason) > 0",
            name="inventory_movement_reason_not_empty",
        ),
        sa.CheckConstraint(
            "reserved_quantity_after <= stock_quantity_after",
            name="inventory_movement_reserved_quantity_after_not_above_stock",
        ),
        sa.CheckConstraint(
            "reserved_quantity_after >= 0",
            name="inventory_movement_reserved_quantity_after_non_negative",
        ),
        sa.CheckConstraint(
            "stock_quantity_after >= 0",
            name="inventory_movement_stock_quantity_after_non_negative",
        ),
        sa.CheckConstraint(
            "stock_quantity_delta <> 0 OR reserved_quantity_delta <> 0",
            name="inventory_movement_has_quantity_change",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            ["payments.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["product_variant_id"],
            ["product_variants.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "inventory_movement_order_created_at_index",
        "inventory_movements",
        ["order_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "inventory_movement_variant_created_at_index",
        "inventory_movements",
        ["product_variant_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_inventory_movements_actor_user_id",
        "inventory_movements",
        ["actor_user_id"],
        unique=False,
    )
    op.create_index(
        "ix_inventory_movements_order_id",
        "inventory_movements",
        ["order_id"],
        unique=False,
    )
    op.create_index(
        "ix_inventory_movements_payment_id",
        "inventory_movements",
        ["payment_id"],
        unique=False,
    )
    op.create_index(
        "ix_inventory_movements_product_variant_id",
        "inventory_movements",
        ["product_variant_id"],
        unique=False,
    )

    variants = bind.execute(
        sa.text(
            """
            SELECT id, stock_quantity, reserved_quantity
            FROM product_variants
            WHERE stock_quantity <> 0 OR reserved_quantity <> 0
            """,
        ),
    ).mappings()
    opening_balance_rows = [
        {
            "id": uuid4(),
            "product_variant_id": variant["id"],
            "movement_type": "opening_balance",
            "stock_quantity_delta": variant["stock_quantity"],
            "reserved_quantity_delta": variant["reserved_quantity"],
            "stock_quantity_after": variant["stock_quantity"],
            "reserved_quantity_after": variant["reserved_quantity"],
            "reason": "Opening balance when inventory audit was introduced",
        }
        for variant in variants
    ]
    if opening_balance_rows:
        op.bulk_insert(
            sa.table(
                "inventory_movements",
                sa.column("id", sa.Uuid()),
                sa.column("product_variant_id", sa.Uuid()),
                sa.column("movement_type", inventory_movement_type),
                sa.column("stock_quantity_delta", sa.Integer()),
                sa.column("reserved_quantity_delta", sa.Integer()),
                sa.column("stock_quantity_after", sa.Integer()),
                sa.column("reserved_quantity_after", sa.Integer()),
                sa.column("reason", sa.String(length=256)),
            ),
            opening_balance_rows,
        )


def downgrade() -> None:
    op.drop_index(
        "ix_inventory_movements_product_variant_id",
        table_name="inventory_movements",
    )
    op.drop_index(
        "ix_inventory_movements_payment_id",
        table_name="inventory_movements",
    )
    op.drop_index(
        "ix_inventory_movements_order_id",
        table_name="inventory_movements",
    )
    op.drop_index(
        "ix_inventory_movements_actor_user_id",
        table_name="inventory_movements",
    )
    op.drop_index(
        "inventory_movement_variant_created_at_index",
        table_name="inventory_movements",
    )
    op.drop_index(
        "inventory_movement_order_created_at_index",
        table_name="inventory_movements",
    )
    op.drop_table("inventory_movements")

    bind = op.get_bind()
    inventory_movement_type.drop(bind, checkfirst=True)
