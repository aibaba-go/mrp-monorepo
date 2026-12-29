"""Vendors and purchase terms (FR-VEN, FR-ITM-07)."""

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
)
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
