"""Items, their groups and units (FR-ITM)."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.tenant_tables import TenantMixin
from app.core.versions import VersionMixin

QUANTITY = Numeric(18, 4)  # BR-GEN-001


class Unit(VersionMixin, TenantMixin, Base):
    __tablename__ = "unit"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)

    name: Mapped[str] = mapped_column(Text)


class UnitConversion(TenantMixin, Base):
    """1 of the unit is `quantity` of `name`: 1 l = 1000 ml."""

    __tablename__ = "unit_conversion"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "unit_id"], ["mrp.unit.tenant_id", "mrp.unit.id"], ondelete="CASCADE"
        ),
        UniqueConstraint("tenant_id", "unit_id", "name"),
        CheckConstraint("quantity > 0", name="quantity"),
    )

    unit_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(Text)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 8))


class ItemGroup(VersionMixin, TenantMixin, Base):
    __tablename__ = "item_group"
    __table_args__ = (UniqueConstraint("tenant_id", "code"),)

    code: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)


class Item(VersionMixin, TenantMixin, Base):
    """Everything that is bought, made, kept or sold."""

    __tablename__ = "item"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "group_id"], ["mrp.item_group.tenant_id", "mrp.item_group.id"]
        ),
        ForeignKeyConstraint(["tenant_id", "unit_id"], ["mrp.unit.tenant_id", "mrp.unit.id"]),
        UniqueConstraint("tenant_id", "code"),  # also of deleted ones: numbers never come back
        # What has quantities or prices of an item refers to it by these, and so holds its unit.
        UniqueConstraint("tenant_id", "id", "unit_id"),
        Index(
            "uq_item_tenant_id_barcode",
            "tenant_id",
            "barcode",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_item_group_id", "tenant_id", "group_id"),
        Index("ix_item_unit_id", "tenant_id", "unit_id"),
        CheckConstraint("source IN ('made', 'purchased')", name="source"),
        CheckConstraint("state IN ('draft', 'active')", name="state"),
        CheckConstraint("selling_price >= 0", name="selling_price"),
        CheckConstraint("reorder_point >= 0", name="reorder_point"),
        CheckConstraint("min_production_quantity >= 0", name="min_production_quantity"),
        CheckConstraint("is_stocked OR reorder_point IS NULL", name="stocked"),
        CheckConstraint(
            "source = 'made' OR (min_production_quantity IS NULL AND NOT separate_order)",
            name="made",
        ),
    )

    code: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    group_id: Mapped[uuid.UUID]
    unit_id: Mapped[uuid.UUID]
    source: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    is_stocked: Mapped[bool]
    is_sellable: Mapped[bool]
    # in the currency of the company
    selling_price: Mapped[Decimal | None] = mapped_column(QUANTITY)
    # 0: never below zero; empty: nobody watches it
    reorder_point: Mapped[Decimal | None] = mapped_column(QUANTITY)
    min_production_quantity: Mapped[Decimal | None] = mapped_column(QUANTITY)
    separate_order: Mapped[bool]
    barcode: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
