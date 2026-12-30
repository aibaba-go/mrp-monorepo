"""Locations, lots, write-offs and the stock ledger (FR-INV)."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    case,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.tenant_tables import TenantMixin
from app.core.versions import VersionMixin

QUANTITY = Numeric(18, 4)  # BR-GEN-001
UNIT_COST = Numeric(18, 6)  # A-04
VALUE = Numeric(30, 2)


def _part_of(column: str, table: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", column], [f"mrp.{table}.tenant_id", f"mrp.{table}.id"]
    )


class Location(VersionMixin, TenantMixin, Base):
    __tablename__ = "location"
    __table_args__ = (
        # the number of a deleted one can be used again
        Index(
            "uq_location_tenant_id_code",
            "tenant_id",
            "code",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    code: Mapped[str] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Lot(VersionMixin, TenantMixin, Base):
    """Goods of one item with one source, cost and place. Its quantities change only together with
    a row of the ledger."""

    __tablename__ = "lot"
    __table_args__ = (
        # the item cannot change its unit while a lot counts in it
        ForeignKeyConstraint(
            ["tenant_id", "item_id", "unit_id"],
            ["mrp.item.tenant_id", "mrp.item.id", "mrp.item.unit_id"],
        ),
        _part_of("location_id", "location"),
        _part_of("split_from_id", "lot"),
        UniqueConstraint("tenant_id", "code"),
        Index("ix_lot_item_id", "tenant_id", "item_id", "received_at"),
        Index("ix_lot_location_id", "tenant_id", "location_id"),
        Index("ix_lot_split_from_id", "tenant_id", "split_from_id"),
        CheckConstraint("status IN ('received', 'canceled')", name="status"),
        CheckConstraint("source IN ('manual', 'count', 'purchase', 'production')", name="source"),
        CheckConstraint("quantity >= 0", name="quantity"),
        CheckConstraint("quantity_consumed BETWEEN 0 AND quantity", name="consumed"),  # INV-02
        CheckConstraint("unit_cost >= 0", name="unit_cost"),
        CheckConstraint(
            "remaining_value >= 0 AND (remaining_value = 0 OR "
            "(quantity_consumed < quantity AND status <> 'canceled'))",
            name="remaining_value",
        ),
        CheckConstraint(
            "(expected_quantity IS NULL) = (expected_on IS NULL) AND (expected_quantity IS NULL "
            "OR (expected_quantity > 0 AND quantity = 0 AND status = 'received'))",
            name="expected",
        ),
    )

    code: Mapped[str] = mapped_column(Text)
    item_id: Mapped[uuid.UUID]
    unit_id: Mapped[uuid.UUID]
    location_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(Text)
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    quantity_consumed: Mapped[Decimal] = mapped_column(QUANTITY)
    unit_cost: Mapped[Decimal] = mapped_column(UNIT_COST)
    remaining_value: Mapped[Decimal] = mapped_column(VALUE)
    source: Mapped[str] = mapped_column(Text)
    split_from_id: Mapped[uuid.UUID | None]
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)
    # Goods that are on their way: nothing of them is there yet.
    expected_quantity: Mapped[Decimal | None] = mapped_column(QUANTITY)
    expected_on: Mapped[date | None]

    @property
    def state(self) -> str:
        """The status as people see it."""
        return "expected" if self.expected_quantity is not None else self.status

    @property
    def left(self) -> Decimal:
        """What orders can count on: there, or coming."""
        return self.remaining if self.expected_quantity is None else self.expected_quantity

    @property
    def remaining(self) -> Decimal:
        """BR-INV-001"""
        if self.status == "canceled":
            return Decimal(0)
        return self.quantity - self.quantity_consumed


REMAINING = case((Lot.status == "canceled", 0), else_=Lot.quantity - Lot.quantity_consumed)
LEFT = func.coalesce(Lot.expected_quantity, REMAINING)
# Which goods are used first: what is there before what is coming (BR-INV-006).
USED_FIRST = (Lot.expected_on.asc().nulls_first(), Lot.received_at, Lot.id)


class WriteOff(TenantMixin, Base):
    """Goods taken out for no order (BR-INV-015)."""

    __tablename__ = "write_off"
    __table_args__ = (
        _part_of("lot_id", "lot"),
        UniqueConstraint("tenant_id", "code"),
        Index("ix_write_off_lot_id", "tenant_id", "lot_id"),
        CheckConstraint(
            "kind IN ('damaged', 'lost', 'sample', 'internal', 'count', 'other')", name="kind"
        ),
        CheckConstraint("status IN ('valid', 'canceled')", name="status"),
        CheckConstraint("quantity > 0", name="quantity"),
    )

    code: Mapped[str] = mapped_column(Text)
    lot_id: Mapped[uuid.UUID]
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    unit_cost: Mapped[Decimal] = mapped_column(UNIT_COST)  # of the lot at that time
    value: Mapped[Decimal] = mapped_column(VALUE)
    kind: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    written_off_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LotUse(TenantMixin, Base):
    """What a line of an order has taken out of a lot. It goes when the goods come back; the
    ledger tells both."""

    __tablename__ = "lot_use"
    __table_args__ = (
        _part_of("lot_id", "lot"),
        Index("ix_lot_use_lot_id", "tenant_id", "lot_id"),
        Index("ix_lot_use_line_id", "tenant_id", "line_id"),
        CheckConstraint("quantity > 0", name="quantity"),
        CheckConstraint("value >= 0", name="value"),
    )
    needs_record = False  # the order tells what it has used

    lot_id: Mapped[uuid.UUID]
    order_kind: Mapped[str] = mapped_column(Text)
    order_id: Mapped[uuid.UUID]
    line_id: Mapped[uuid.UUID]
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
    unit_cost: Mapped[Decimal] = mapped_column(UNIT_COST)  # of the lot at that time
    value: Mapped[Decimal] = mapped_column(VALUE)


class StockMove(TenantMixin, Base):
    """The stock ledger (BR-INV-017). Rows are only added: the backend has no right to change or
    delete them."""

    __tablename__ = "stock_move"
    __table_args__ = (
        _part_of("lot_id", "lot"),
        _part_of("item_id", "item"),
        _part_of("location_id", "location"),
        Index("ix_stock_move_lot_id", "tenant_id", "lot_id"),
        Index("ix_stock_move_item_id", "tenant_id", "item_id", "moved_at"),
        Index("ix_stock_move_location_id", "tenant_id", "location_id"),
        Index("ix_stock_move_moved_at", "tenant_id", "moved_at"),
        CheckConstraint(
            "reason IN ('manual', 'count', 'cancel', 'write_off', 'undo', 'relocation', "
            "'revaluation', 'purchase', 'production', 'consumption', "
            "'shipment')",
            name="reason",
        ),
        CheckConstraint("(document_kind IS NULL) = (document_id IS NULL)", name="document"),
    )
    needs_record = False  # the use case records what it did

    lot_id: Mapped[uuid.UUID]
    item_id: Mapped[uuid.UUID]
    location_id: Mapped[uuid.UUID]
    moved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)  # 0: only the value changes
    value: Mapped[Decimal] = mapped_column(VALUE)
    reason: Mapped[str] = mapped_column(Text)
    document_kind: Mapped[str | None] = mapped_column(Text)
    document_id: Mapped[uuid.UUID | None]
    actor_kind: Mapped[str] = mapped_column(Text)
    actor_name: Mapped[str | None] = mapped_column(Text)


class Booking(TenantMixin, Base):
    """Goods of a lot that are kept for a line of an order; without a lot: what it still waits
    for (BR-INV-007, 010). A line has one row for each lot, and one gap."""

    __tablename__ = "booking"
    __table_args__ = (
        _part_of("item_id", "item"),
        _part_of("lot_id", "lot"),
        UniqueConstraint("tenant_id", "line_id", "lot_id", postgresql_nulls_not_distinct=True),
        Index("ix_booking_item_id", "tenant_id", "item_id"),
        Index("ix_booking_lot_id", "tenant_id", "lot_id"),
        Index("ix_booking_order_id", "tenant_id", "order_id"),
        CheckConstraint("quantity > 0", name="quantity"),
    )
    needs_record = False  # the order tells what has changed for it

    item_id: Mapped[uuid.UUID]
    lot_id: Mapped[uuid.UUID | None]
    # Of a later module, so without foreign keys; it releases them with the lines.
    order_kind: Mapped[str] = mapped_column(Text, server_default="customer_order")
    order_id: Mapped[uuid.UUID]
    line_id: Mapped[uuid.UUID]
    needed_on: Mapped[date | None]  # A-03
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    quantity: Mapped[Decimal] = mapped_column(QUANTITY)
