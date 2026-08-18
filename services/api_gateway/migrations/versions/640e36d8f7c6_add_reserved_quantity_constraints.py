"""add reserved quantity constraints

Revision ID: 640e36d8f7c6
Revises: d79a5216b2bc
Create Date: 2026-08-18 21:20:24.124977

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '640e36d8f7c6'
down_revision: Union[str, Sequence[str], None] = 'd79a5216b2bc'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_check_constraint(
        "product_variant_reserved_quantity_non_negative",
        "product_variants",
        "reserved_quantity >= 0",
    )
    op.create_check_constraint(
        "product_variant_reserved_quantity_not_above_stock",
        "product_variants",
        "reserved_quantity <= stock_quantity",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        "product_variant_reserved_quantity_not_above_stock",
        "product_variants",
        type_="check",
    )
    op.drop_constraint(
        "product_variant_reserved_quantity_non_negative",
        "product_variants",
        type_="check",
    )
