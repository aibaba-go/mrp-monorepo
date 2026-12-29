"""Customers, their addresses and people, and what was talked about (FR-CRM)."""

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
)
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
