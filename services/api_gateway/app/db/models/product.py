from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    Uuid,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint(
            "sort_order >= 0",
            name="product_sort_order_non_negative",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    slug: Mapped[str] = mapped_column(
        String(128),
        unique=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(256))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=true(),
    )
    sort_order: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class ProductVariant(Base):
    __tablename__ = "product_variants"
    __table_args__ = (
        CheckConstraint(
            "price_amount > 0",
            name="product_variant_price_amount_positive",
        ),
        CheckConstraint(
            "cost_amount >= 0",
            name="product_variant_cost_amount_non_negative",
        ),
        CheckConstraint(
            "stock_quantity >= 0",
            name="product_variant_stock_quantity_non_negative",
        ),
        CheckConstraint(
            "reserved_quantity >= 0",
            name="product_variant_reserved_quantity_non_negative",
        ),
        CheckConstraint(
            "reserved_quantity <= stock_quantity",
            name="product_variant_reserved_quantity_not_above_stock",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    product_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id"),
        index=True,
    )
    sku: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(256))
    price_amount: Mapped[int] = mapped_column(Integer)
    cost_amount: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(
        String(3),
        default="EUR",
        server_default="EUR",
    )
    stock_quantity: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
    )
    reserved_quantity: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=true(),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class ProductImage(Base):
    __tablename__ = "product_images"
    __table_args__ = (
        CheckConstraint(
            "(product_id IS NOT NULL) <> (product_variant_id IS NOT NULL)",
            name="product_image_has_exactly_one_owner",
        ),
        CheckConstraint(
            "length(image_url) > 0",
            name="product_image_url_not_empty",
        ),
        CheckConstraint(
            "sort_order >= 0",
            name="product_image_sort_order_non_negative",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    product_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    product_variant_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("product_variants.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    image_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    sort_order: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
