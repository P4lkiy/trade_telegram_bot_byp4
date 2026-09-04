from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.db.models.inventory import InventoryMovementType
from app.db.models.product import ProductVariant
from app.services.inventory import InventoryMovementError, apply_inventory_movement


def build_product_variant() -> ProductVariant:
    return ProductVariant(
        id=uuid4(),
        product_id=uuid4(),
        sku="TEST-INVENTORY-001",
        title="Test inventory variant",
        price_amount=1000,
        cost_amount=500,
        currency="EUR",
        stock_quantity=10,
        reserved_quantity=2,
        is_active=True,
    )


def test_apply_inventory_movement_updates_balance_and_records_snapshot() -> None:
    session = Mock()
    variant = build_product_variant()
    actor_user_id = uuid4()

    movement = apply_inventory_movement(
        session=session,
        product_variant=variant,
        movement_type=InventoryMovementType.ADJUSTMENT,
        stock_quantity_delta=5,
        reserved_quantity_delta=0,
        actor_user_id=actor_user_id,
        reason="  Stock delivery received  ",
    )

    assert variant.stock_quantity == 15
    assert variant.reserved_quantity == 2
    assert movement.product_variant_id == variant.id
    assert movement.movement_type is InventoryMovementType.ADJUSTMENT
    assert movement.stock_quantity_delta == 5
    assert movement.reserved_quantity_delta == 0
    assert movement.stock_quantity_after == 15
    assert movement.reserved_quantity_after == 2
    assert movement.actor_user_id == actor_user_id
    assert movement.reason == "Stock delivery received"
    session.add.assert_called_once_with(movement)


def test_apply_inventory_movement_rejects_invalid_balance_without_mutation() -> None:
    session = Mock()
    variant = build_product_variant()

    with pytest.raises(
        InventoryMovementError,
        match="reserved quantity cannot exceed stock quantity",
    ):
        apply_inventory_movement(
            session=session,
            product_variant=variant,
            movement_type=InventoryMovementType.ADJUSTMENT,
            stock_quantity_delta=-9,
            reserved_quantity_delta=0,
            reason="Inventory count",
        )

    assert variant.stock_quantity == 10
    assert variant.reserved_quantity == 2
    session.add.assert_not_called()
