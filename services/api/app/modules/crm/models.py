"""Customers, their addresses and people, and what was talked about (FR-CRM)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.tenant_tables import TenantMixin
from app.core.versions import VersionMixin


class Customer(VersionMixin, TenantMixin, Base):
    __tablename__ = "customer"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code"),  # also of deleted ones: numbers never come back
        # Somebody who leaves the company does not take the customers along.
        ForeignKeyConstraint(
            ["tenant_id", "manager_id"],
            ["mrp.membership.tenant_id", "mrp.membership.id"],
            ondelete="SET NULL (manager_id)",
        ),
        Index("ix_customer_manager_id", "tenant_id", "manager_id"),
        Index("ix_customer_next_contact_on", "tenant_id", "next_contact_on"),
        CheckConstraint(
            "status IN ('no_contact', 'no_interest', 'interested', 'regular')", name="status"
        ),
        CheckConstraint("language IN ('th', 'en')", name="language"),
        CheckConstraint("discount BETWEEN 0 AND 100", name="discount"),
        CheckConstraint("payment_days >= 0", name="payment_days"),
        CheckConstraint("payment_from IN ('invoice_date', 'end_of_month')", name="payment_from"),
        CheckConstraint("country = 'TH' OR branch_code IS NULL", name="branch_code"),
    )

    code: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    other_name: Mapped[str | None] = mapped_column(Text)  # in another language
    status: Mapped[str] = mapped_column(Text)
    manager_id: Mapped[uuid.UUID | None]  # a membership
    country: Mapped[str] = mapped_column(Text)
    tax_id: Mapped[str | None] = mapped_column(Text)
    branch_code: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    website: Mapped[str | None] = mapped_column(Text)
    currency: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(Text)  # of the documents
    discount: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))  # percent
    payment_days: Mapped[int | None]
    payment_from: Mapped[str] = mapped_column(Text)
    next_contact_on: Mapped[date | None]
    # Of the newest interaction; kept here to sort by it.
    last_contact_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CustomerAddress(TenantMixin, Base):
    __tablename__ = "customer_address"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["mrp.customer.tenant_id", "mrp.customer.id"],
            ondelete="CASCADE",
        ),
        Index("ix_customer_address_customer_id", "tenant_id", "customer_id"),
        CheckConstraint("kind IN ('billing', 'shipping', 'other')", name="kind"),
    )

    customer_id: Mapped[uuid.UUID]
    place: Mapped[int]
    kind: Mapped[str] = mapped_column(Text)
    is_default: Mapped[bool]  # of its kind
    recipient: Mapped[str | None] = mapped_column(Text)
    line1: Mapped[str] = mapped_column(Text)
    line2: Mapped[str | None] = mapped_column(Text)
    district: Mapped[str | None] = mapped_column(Text)
    province: Mapped[str | None] = mapped_column(Text)
    postcode: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)


class CustomerContact(TenantMixin, Base):
    __tablename__ = "customer_contact"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["mrp.customer.tenant_id", "mrp.customer.id"],
            ondelete="CASCADE",
        ),
        Index("ix_customer_contact_customer_id", "tenant_id", "customer_id"),
    )

    customer_id: Mapped[uuid.UUID]
    place: Mapped[int]
    name: Mapped[str] = mapped_column(Text)
    job_title: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)


class Interaction(VersionMixin, TenantMixin, Base):
    """A call, a visit or a message."""

    __tablename__ = "interaction"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"], ["mrp.customer.tenant_id", "mrp.customer.id"]
        ),
        Index("ix_interaction_customer_id", "tenant_id", "customer_id", "happened_at"),
        CheckConstraint("kind IN ('call', 'visit', 'email', 'message', 'other')", name="kind"),
    )

    customer_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(Text)
    happened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Names, as they were: the people may leave later.
    contact_name: Mapped[str | None] = mapped_column(Text)
    author_kind: Mapped[str] = mapped_column(Text)
    author_name: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)


class Inquiry(VersionMixin, TenantMixin, Base):
    """What a customer asks for (FR-INQ-01)."""

    __tablename__ = "inquiry"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"], ["mrp.customer.tenant_id", "mrp.customer.id"]
        ),
        ForeignKeyConstraint(
            ["tenant_id", "manager_id"],
            ["mrp.membership.tenant_id", "mrp.membership.id"],
            ondelete="SET NULL (manager_id)",
        ),
        Index("ix_inquiry_customer_id", "tenant_id", "customer_id"),
        Index("ix_inquiry_manager_id", "tenant_id", "manager_id"),
        Index("ix_inquiry_received_on", "tenant_id", "received_on"),
        CheckConstraint("status IN ('new', 'evaluating', 'quoted', 'won', 'lost')", name="status"),
        CheckConstraint("(status = 'lost') = (lost_reason IS NOT NULL)", name="lost_reason"),
    )

    code: Mapped[str] = mapped_column(Text)
    customer_id: Mapped[uuid.UUID]  # stays for ever
    title: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    lost_reason: Mapped[str | None] = mapped_column(Text)
    contact_name: Mapped[str | None] = mapped_column(Text)
    customer_reference: Mapped[str | None] = mapped_column(Text)
    received_on: Mapped[date]
    wanted_on: Mapped[date | None]
    manager_id: Mapped[uuid.UUID | None]  # a membership
    notes: Mapped[str | None] = mapped_column(Text)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InquiryLine(TenantMixin, Base):
    """Keeps its ID while the inquiry changes: quotations refer to it."""

    __tablename__ = "inquiry_line"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "inquiry_id"],
            ["mrp.inquiry.tenant_id", "mrp.inquiry.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(["tenant_id", "unit_id"], ["mrp.unit.tenant_id", "mrp.unit.id"]),
        # The item keeps its unit as long as somebody has asked for so many of it.
        ForeignKeyConstraint(
            ["tenant_id", "item_id", "unit_id"],
            ["mrp.item.tenant_id", "mrp.item.id", "mrp.item.unit_id"],
        ),
        Index("ix_inquiry_line_inquiry_id", "tenant_id", "inquiry_id"),
        Index("ix_inquiry_line_item_id", "tenant_id", "item_id"),
        Index("ix_inquiry_line_unit_id", "tenant_id", "unit_id"),
        CheckConstraint(
            "cardinality(quantities) BETWEEN 1 AND 5 AND 0 < ALL (quantities)", name="quantities"
        ),
    )

    inquiry_id: Mapped[uuid.UUID]
    place: Mapped[int]
    requirement: Mapped[str] = mapped_column(Text)
    item_id: Mapped[uuid.UUID | None]
    unit_id: Mapped[uuid.UUID]
    quantities: Mapped[list[Decimal]] = mapped_column(ARRAY(Numeric(18, 4)))


class Quotation(VersionMixin, TenantMixin, Base):
    """What stays the same in all versions of an offer (FR-INQ-08)."""

    __tablename__ = "quotation"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"], ["mrp.customer.tenant_id", "mrp.customer.id"]
        ),
        ForeignKeyConstraint(
            ["tenant_id", "inquiry_id"], ["mrp.inquiry.tenant_id", "mrp.inquiry.id"]
        ),
        ForeignKeyConstraint(
            ["tenant_id", "manager_id"],
            ["mrp.membership.tenant_id", "mrp.membership.id"],
            ondelete="SET NULL (manager_id)",
        ),
        Index("ix_quotation_customer_id", "tenant_id", "customer_id"),
        Index("ix_quotation_inquiry_id", "tenant_id", "inquiry_id"),
        Index("ix_quotation_manager_id", "tenant_id", "manager_id"),
    )

    code: Mapped[str] = mapped_column(Text)
    customer_id: Mapped[uuid.UUID]  # stays for ever, like the inquiry
    inquiry_id: Mapped[uuid.UUID | None]
    title: Mapped[str] = mapped_column(Text)
    manager_id: Mapped[uuid.UUID | None]  # a membership
    number: Mapped[int]  # of the current version, the highest there is
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class QuotationVersion(TenantMixin, Base):
    """Stays as it is from the moment it is sent (FR-INQ-12)."""

    __tablename__ = "quotation_version"
    __table_args__ = (
        UniqueConstraint("tenant_id", "quotation_id", "number"),
        ForeignKeyConstraint(
            ["tenant_id", "quotation_id"], ["mrp.quotation.tenant_id", "mrp.quotation.id"]
        ),
        CheckConstraint(
            "status IN ('draft', 'sent', 'accepted', 'rejected', 'replaced')", name="status"
        ),
        CheckConstraint(
            "(status = 'rejected') = (reject_reason IS NOT NULL)", name="reject_reason"
        ),
        CheckConstraint("language IN ('th', 'en')", name="language"),
        CheckConstraint("tax_rate BETWEEN 0 AND 100", name="tax_rate"),
        CheckConstraint("discount BETWEEN 0 AND 100", name="discount"),
        CheckConstraint("payment_days >= 0", name="payment_days"),
        CheckConstraint("payment_from IN ('invoice_date', 'end_of_month')", name="payment_from"),
    )

    quotation_id: Mapped[uuid.UUID]
    number: Mapped[int]
    status: Mapped[str] = mapped_column(Text)
    currency: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(Text)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))  # percent
    discount: Mapped[Decimal] = mapped_column(Numeric(5, 2))  # percent of all lines
    valid_until: Mapped[date | None]
    payment_days: Mapped[int | None]
    payment_from: Mapped[str] = mapped_column(Text)
    contact_name: Mapped[str | None] = mapped_column(Text)
    delivery: Mapped[str | None] = mapped_column(Text)  # when and how, in words
    notes: Mapped[str | None] = mapped_column(Text)  # for the customer
    reject_reason: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When it was sent: what 1 of its currency was worth in that of the company.
    exchange_rate: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    # And all that its PDF says besides this version, as it was then (FR-DOC-07).
    document: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # For the list; empty while it is not clear which quantities count.
    gross: Mapped[Decimal | None] = mapped_column(Numeric)


class QuotationLine(TenantMixin, Base):
    __tablename__ = "quotation_line"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "version_id"],
            ["mrp.quotation_version.tenant_id", "mrp.quotation_version.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(["tenant_id", "unit_id"], ["mrp.unit.tenant_id", "mrp.unit.id"]),
        # The item keeps its unit as long as somebody has a price for so many of it.
        ForeignKeyConstraint(
            ["tenant_id", "item_id", "unit_id"],
            ["mrp.item.tenant_id", "mrp.item.id", "mrp.item.unit_id"],
        ),
        ForeignKeyConstraint(["tenant_id", "bom_id"], ["mrp.bom.tenant_id", "mrp.bom.id"]),
        Index("ix_quotation_line_version_id", "tenant_id", "version_id"),
        Index("ix_quotation_line_item_id", "tenant_id", "item_id"),
        Index("ix_quotation_line_unit_id", "tenant_id", "unit_id"),
        CheckConstraint("discount BETWEEN 0 AND 100", name="discount"),
    )

    version_id: Mapped[uuid.UUID]
    place: Mapped[int]
    description: Mapped[str] = mapped_column(Text)
    item_id: Mapped[uuid.UUID | None]
    unit_id: Mapped[uuid.UUID]
    discount: Mapped[Decimal] = mapped_column(Numeric(5, 2))  # percent
    # When it was sent: what the costs were worked out with.
    bom_id: Mapped[uuid.UUID | None]
    bom_revision: Mapped[int | None]


class QuotationPrice(TenantMixin, Base):
    """One of up to five quantities of a line, of which the customer takes one."""

    __tablename__ = "quotation_price"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "line_id"],
            ["mrp.quotation_line.tenant_id", "mrp.quotation_line.id"],
            ondelete="CASCADE",
        ),
        Index("ix_quotation_price_line_id", "tenant_id", "line_id"),
        CheckConstraint("quantity > 0", name="quantity"),
        CheckConstraint("price >= 0", name="price"),
    )

    line_id: Mapped[uuid.UUID]
    place: Mapped[int]
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    price: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))  # empty while it is a draft
    chosen: Mapped[bool]
    # When it was sent, in the currency of the company.
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric)
    cost_complete: Mapped[bool | None]
    without_routing: Mapped[bool | None]


class CustomerOrder(VersionMixin, TenantMixin, Base):
    """What a customer has confirmed to want (FR-SAL-01)."""

    __tablename__ = "customer_order"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"], ["mrp.customer.tenant_id", "mrp.customer.id"]
        ),
        ForeignKeyConstraint(
            ["tenant_id", "quotation_id"], ["mrp.quotation.tenant_id", "mrp.quotation.id"]
        ),
        ForeignKeyConstraint(
            ["tenant_id", "manager_id"],
            ["mrp.membership.tenant_id", "mrp.membership.id"],
            ondelete="SET NULL (manager_id)",
        ),
        Index("ix_customer_order_customer_id", "tenant_id", "customer_id"),
        Index("ix_customer_order_quotation_id", "tenant_id", "quotation_id"),
        Index("ix_customer_order_manager_id", "tenant_id", "manager_id"),
        Index("ix_customer_order_deliver_on", "tenant_id", "deliver_on"),
        CheckConstraint("status IN ('draft', 'confirmed', 'canceled')", name="status"),
        CheckConstraint("(quotation_id IS NULL) = (quotation_number IS NULL)", name="quotation"),
        CheckConstraint("language IN ('th', 'en')", name="language"),
        CheckConstraint("tax_rate BETWEEN 0 AND 100", name="tax_rate"),
        CheckConstraint("discount BETWEEN 0 AND 100", name="discount"),
        CheckConstraint("payment_days >= 0", name="payment_days"),
        CheckConstraint("payment_from IN ('invoice_date', 'end_of_month')", name="payment_from"),
        CheckConstraint("deleted_at IS NULL OR status = 'draft'", name="deleted"),
    )

    code: Mapped[str] = mapped_column(Text)
    customer_id: Mapped[uuid.UUID]  # stays for ever
    quotation_id: Mapped[uuid.UUID | None]
    quotation_number: Mapped[int | None]  # the version that was accepted
    status: Mapped[str] = mapped_column(Text)
    customer_reference: Mapped[str | None] = mapped_column(Text)  # their purchase order
    manager_id: Mapped[uuid.UUID | None]  # a membership
    contact_name: Mapped[str | None] = mapped_column(Text)
    currency: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(Text)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))  # percent
    discount: Mapped[Decimal] = mapped_column(Numeric(5, 2))  # percent of all lines
    deliver_on: Mapped[date | None]
    delivery_terms: Mapped[str | None] = mapped_column(Text)
    shipping_address: Mapped[str | None] = mapped_column(Text)  # as it was, in words
    payment_days: Mapped[int | None]
    payment_from: Mapped[str] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)  # for the customer
    internal_notes: Mapped[str | None] = mapped_column(Text)
    gross: Mapped[Decimal | None] = mapped_column(Numeric)  # for the list
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # What both sides were called at that moment, for the paper (FR-DOC-07).
    document: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # Follows the bookings while it is confirmed (BR-SAL-008); here so that lists can ask for it.
    goods_ready: Mapped[bool] = mapped_column(server_default=false())
    goods_booked: Mapped[bool] = mapped_column(server_default=false())  # perhaps still coming
    # All of it has left; the status stays `confirmed`, which the previous version knows.
    is_shipped: Mapped[bool] = mapped_column(server_default=false())
    # Nothing is left to do for it (BR-SAL-013). Counts only while all of it has left: the
    # previous version can take a shipment back, and does not know this column.
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def state(self) -> str:
        """The status as people see it."""
        if self.is_shipped:
            return "shipped" if self.closed_at is None else "closed"
        if self.goods_ready:
            return "ready"
        return "preparing" if self.goods_booked else self.status


class CustomerOrderLine(TenantMixin, Base):
    """Keeps its ID while the order changes: what is made and booked for it refers to it."""

    __tablename__ = "customer_order_line"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["mrp.customer_order.tenant_id", "mrp.customer_order.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(["tenant_id", "unit_id"], ["mrp.unit.tenant_id", "mrp.unit.id"]),
        # The item keeps its unit as long as somebody has ordered so many of it.
        ForeignKeyConstraint(
            ["tenant_id", "item_id", "unit_id"],
            ["mrp.item.tenant_id", "mrp.item.id", "mrp.item.unit_id"],
        ),
        ForeignKeyConstraint(
            ["tenant_id", "bom_id", "item_id"],
            ["mrp.bom.tenant_id", "mrp.bom.id", "mrp.bom.item_id"],
        ),
        Index("ix_customer_order_line_order_id", "tenant_id", "order_id"),
        Index("ix_customer_order_line_item_id", "tenant_id", "item_id"),
        Index("ix_customer_order_line_unit_id", "tenant_id", "unit_id"),
        Index("ix_customer_order_line_bom_id", "tenant_id", "bom_id"),
        CheckConstraint("quantity > 0", name="quantity"),
        CheckConstraint("shipped BETWEEN 0 AND quantity", name="shipped"),
        CheckConstraint("price >= 0", name="price"),
        CheckConstraint("discount BETWEEN 0 AND 100", name="discount"),
        CheckConstraint("(bom_id IS NULL) = (bom_revision IS NULL)", name="bom"),
    )

    order_id: Mapped[uuid.UUID]
    place: Mapped[int]
    description: Mapped[str] = mapped_column(Text)
    item_id: Mapped[uuid.UUID | None]
    unit_id: Mapped[uuid.UUID]
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    price: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))  # needed to confirm it
    discount: Mapped[Decimal] = mapped_column(Numeric(5, 2))  # percent
    deliver_on: Mapped[date | None]  # empty: that of the order
    shipped: Mapped[Decimal] = mapped_column(Numeric(18, 4), server_default="0")
    # Since it was confirmed: what it is made by.
    bom_id: Mapped[uuid.UUID | None]
    bom_revision: Mapped[int | None]
