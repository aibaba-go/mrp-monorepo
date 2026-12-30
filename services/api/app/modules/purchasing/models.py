"""Vendors and purchase terms (FR-VEN, FR-ITM-07)."""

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


class Vendor(VersionMixin, TenantMixin, Base):
    __tablename__ = "vendor"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code"),  # also of deleted ones: numbers never come back
        UniqueConstraint("tenant_id", "id", "currency"),  # purchase terms hold on to the currency
        CheckConstraint("lead_time_days >= 0", name="lead_time_days"),
        CheckConstraint("payment_days >= 0", name="payment_days"),
        CheckConstraint("payment_from IN ('invoice_date', 'end_of_month')", name="payment_from"),
        CheckConstraint("country = 'TH' OR branch_code IS NULL", name="branch_code"),
    )

    code: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    other_name: Mapped[str | None] = mapped_column(Text)  # in another language
    tax_id: Mapped[str | None] = mapped_column(Text)
    branch_code: Mapped[str | None] = mapped_column(Text)  # Thailand; 00000 is the head office
    phone: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    website: Mapped[str | None] = mapped_column(Text)
    address_line1: Mapped[str | None] = mapped_column(Text)
    address_line2: Mapped[str | None] = mapped_column(Text)
    district: Mapped[str | None] = mapped_column(Text)
    province: Mapped[str | None] = mapped_column(Text)
    postcode: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str] = mapped_column(Text)
    currency: Mapped[str] = mapped_column(Text)
    lead_time_days: Mapped[int | None]
    payment_days: Mapped[int | None]
    payment_from: Mapped[str] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class VendorContact(TenantMixin, Base):
    __tablename__ = "vendor_contact"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "vendor_id"],
            ["mrp.vendor.tenant_id", "mrp.vendor.id"],
            ondelete="CASCADE",
        ),
        Index("ix_vendor_contact_vendor_id", "tenant_id", "vendor_id"),
    )

    vendor_id: Mapped[uuid.UUID]
    place: Mapped[int]  # the order in which people see them
    name: Mapped[str] = mapped_column(Text)
    job_title: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)


class PurchaseTerm(VersionMixin, TenantMixin, Base):
    """What a vendor asks for an item. The foreign keys include the unit of the item and the
    currency of the vendor: while a term exists, neither can change, as it would change the
    meaning of the price."""

    __tablename__ = "purchase_term"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "item_id", "unit_id"],
            ["mrp.item.tenant_id", "mrp.item.id", "mrp.item.unit_id"],
        ),
        ForeignKeyConstraint(
            ["tenant_id", "vendor_id", "currency"],
            ["mrp.vendor.tenant_id", "mrp.vendor.id", "mrp.vendor.currency"],
        ),
        Index("ix_purchase_term_item_id", "tenant_id", "item_id"),
        Index("ix_purchase_term_vendor_id", "tenant_id", "vendor_id"),
        CheckConstraint("price >= 0", name="price"),
        CheckConstraint("lead_time_days >= 0", name="lead_time_days"),
        CheckConstraint("min_quantity >= 0", name="min_quantity"),
        CheckConstraint("conversion > 0", name="conversion"),
        CheckConstraint(
            "vendor_unit IS NOT NULL OR (conversion = 1 AND NOT whole_units_only)",
            name="vendor_unit",
        ),
    )

    item_id: Mapped[uuid.UUID]
    unit_id: Mapped[uuid.UUID]
    vendor_id: Mapped[uuid.UUID]
    currency: Mapped[str] = mapped_column(Text)
    priority: Mapped[int]
    vendor_part_no: Mapped[str | None] = mapped_column(Text)
    # Price and minimum are for the unit of the vendor, if it has one, else for the stock unit.
    price: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    lead_time_days: Mapped[int | None]  # empty: that of the vendor
    min_quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    vendor_unit: Mapped[str | None] = mapped_column(Text)
    conversion: Mapped[Decimal] = mapped_column(Numeric(18, 8))  # stock units in one of the vendor
    whole_units_only: Mapped[bool]


class PurchaseOrder(VersionMixin, TenantMixin, Base):
    """What was ordered from a vendor (FR-PUR-02)."""

    __tablename__ = "purchase_order"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code"),
        ForeignKeyConstraint(["tenant_id", "vendor_id"], ["mrp.vendor.tenant_id", "mrp.vendor.id"]),
        ForeignKeyConstraint(
            ["tenant_id", "manager_id"],
            ["mrp.membership.tenant_id", "mrp.membership.id"],
            ondelete="SET NULL (manager_id)",
        ),
        Index("ix_purchase_order_vendor_id", "tenant_id", "vendor_id"),
        Index("ix_purchase_order_manager_id", "tenant_id", "manager_id"),
        Index("ix_purchase_order_expected_on", "tenant_id", "expected_on"),
        CheckConstraint("status IN ('new', 'ordered', 'received', 'canceled')", name="status"),
        CheckConstraint("exchange_rate > 0", name="exchange_rate"),
        CheckConstraint("tax_rate BETWEEN 0 AND 100", name="tax_rate"),
        CheckConstraint("discount BETWEEN 0 AND 100", name="discount"),
        CheckConstraint("fees >= 0", name="fees"),
        CheckConstraint("deleted_at IS NULL OR status = 'new'", name="deleted"),
    )

    code: Mapped[str] = mapped_column(Text)
    vendor_id: Mapped[uuid.UUID]  # stays for ever
    status: Mapped[str] = mapped_column(Text)
    vendor_reference: Mapped[str | None] = mapped_column(Text)  # their number of it
    manager_id: Mapped[uuid.UUID | None]  # a membership
    currency: Mapped[str] = mapped_column(Text)
    # What 1 of its currency is worth in that of the company; needed to order.
    exchange_rate: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))  # percent
    discount: Mapped[Decimal] = mapped_column(Numeric(5, 2))  # percent of all lines
    fees: Mapped[Decimal] = mapped_column(Numeric(16, 2))  # freight and others, without tax
    ordered_on: Mapped[date | None]
    # What both sides were called at that moment, and how it is paid, for the paper (FR-DOC-07).
    document: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    expected_on: Mapped[date | None]  # of the lines that say nothing else
    notes: Mapped[str | None] = mapped_column(Text)  # for the vendor
    internal_notes: Mapped[str | None] = mapped_column(Text)
    gross: Mapped[Decimal | None] = mapped_column(Numeric)  # for the list, with the fees
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PurchaseOrderLine(TenantMixin, Base):
    """When a part of it arrives, that becomes a line of its own (BR-PUR-005)."""

    __tablename__ = "purchase_order_line"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["mrp.purchase_order.tenant_id", "mrp.purchase_order.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(["tenant_id", "unit_id"], ["mrp.unit.tenant_id", "mrp.unit.id"]),
        ForeignKeyConstraint(["tenant_id", "lot_id"], ["mrp.lot.tenant_id", "mrp.lot.id"]),
        # The item keeps its unit as long as somebody has ordered so many of it.
        ForeignKeyConstraint(
            ["tenant_id", "item_id", "unit_id"],
            ["mrp.item.tenant_id", "mrp.item.id", "mrp.item.unit_id"],
        ),
        Index("ix_purchase_order_line_order_id", "tenant_id", "order_id"),
        Index("ix_purchase_order_line_item_id", "tenant_id", "item_id"),
        Index("ix_purchase_order_line_unit_id", "tenant_id", "unit_id"),
        Index("ix_purchase_order_line_lot_id", "tenant_id", "lot_id"),
        CheckConstraint("quantity > 0", name="quantity"),
        CheckConstraint("price >= 0", name="price"),
        CheckConstraint("conversion > 0", name="conversion"),
        CheckConstraint("vendor_unit IS NOT NULL OR conversion = 1", name="vendor_unit"),
    )

    order_id: Mapped[uuid.UUID]
    place: Mapped[int]
    description: Mapped[str] = mapped_column(Text)
    item_id: Mapped[uuid.UUID | None]
    unit_id: Mapped[uuid.UUID]  # that of the item
    vendor_part_no: Mapped[str | None] = mapped_column(Text)
    # Quantity and price are for the unit of the vendor, if there is one.
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    vendor_unit: Mapped[str | None] = mapped_column(Text)
    conversion: Mapped[Decimal] = mapped_column(Numeric(18, 8))  # stock units in one of the vendor
    price: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))  # needed to order it
    expected_on: Mapped[date | None]  # empty: that of the order
    lot_id: Mapped[uuid.UUID | None]  # its goods, from ordering on
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ordered_quantity: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))  # if more has come
