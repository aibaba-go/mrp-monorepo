"""Shipments to customers (FR-SHP)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.tenant_tables import TenantMixin
from app.core.versions import VersionMixin


class Shipment(VersionMixin, TenantMixin, Base):
    """Goods of one customer order that leave together."""

    __tablename__ = "shipment"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code"),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"], ["mrp.customer_order.tenant_id", "mrp.customer_order.id"]
        ),
        Index("ix_shipment_order_id", "tenant_id", "order_id"),
        CheckConstraint("status IN ('new', 'shipped', 'canceled')", name="status"),
        CheckConstraint("(status = 'shipped') = (shipped_at IS NOT NULL)", name="shipped"),
        CheckConstraint(
            "delivered_on IS NOT NULL OR (received_by IS NULL AND delivery_note IS NULL)",
            name="delivered",
        ),
        CheckConstraint("delivered_on IS NULL OR status = 'shipped'", name="delivery"),
    )

    code: Mapped[str] = mapped_column(Text)
    order_id: Mapped[uuid.UUID]  # stays for ever
    status: Mapped[str] = mapped_column(Text)
    ship_on: Mapped[date | None]  # as planned
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    address: Mapped[str | None] = mapped_column(Text)  # as it was in the order
    tracking_no: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)  # for the customer
    # What both sides were called when it left, for the paper (FR-DOC-07).
    document: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # The customer has got it (FR-SHP-12).
    delivered_on: Mapped[date | None]
    received_by: Mapped[str | None] = mapped_column(Text)
    delivery_note: Mapped[str | None] = mapped_column(Text)


class ShipmentLine(TenantMixin, Base):
    __tablename__ = "shipment_line"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "shipment_id"],
            ["mrp.shipment.tenant_id", "mrp.shipment.id"],
            ondelete="CASCADE",
        ),
        # Only a canceled shipment outlives the line of the order.
        ForeignKeyConstraint(
            ["tenant_id", "order_line_id"],
            ["mrp.customer_order_line.tenant_id", "mrp.customer_order_line.id"],
            ondelete="SET NULL (order_line_id)",
        ),
        ForeignKeyConstraint(["tenant_id", "unit_id"], ["mrp.unit.tenant_id", "mrp.unit.id"]),
        ForeignKeyConstraint(["tenant_id", "lot_id"], ["mrp.lot.tenant_id", "mrp.lot.id"]),
        ForeignKeyConstraint(
            ["tenant_id", "item_id", "unit_id"],
            ["mrp.item.tenant_id", "mrp.item.id", "mrp.item.unit_id"],
        ),
        Index("ix_shipment_line_shipment_id", "tenant_id", "shipment_id"),
        Index("ix_shipment_line_order_line_id", "tenant_id", "order_line_id"),
        Index("ix_shipment_line_lot_id", "tenant_id", "lot_id"),
        Index("ix_shipment_line_item_id", "tenant_id", "item_id"),
        Index("ix_shipment_line_unit_id", "tenant_id", "unit_id"),
        CheckConstraint("quantity > 0", name="quantity"),
    )

    shipment_id: Mapped[uuid.UUID]
    order_line_id: Mapped[uuid.UUID | None]
    description: Mapped[str] = mapped_column(Text)
    item_id: Mapped[uuid.UUID | None]
    unit_id: Mapped[uuid.UUID]
    lot_id: Mapped[uuid.UUID | None]  # empty for what is not kept in stock
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4))
