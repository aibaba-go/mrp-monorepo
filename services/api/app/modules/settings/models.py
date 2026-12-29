"""Settings of a company that have a table of their own."""

import uuid
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    LargeBinary,
    Numeric,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.tenant_tables import TenantMixin
from app.core.versions import VersionMixin


class ExchangeRate(TenantMixin, Base):
    """What one unit of a currency is worth in the currency of the company (BR-GEN-004)."""

    __tablename__ = "exchange_rate"
    __table_args__ = (
        UniqueConstraint("tenant_id", "currency"),
        CheckConstraint("rate > 0", name="rate"),
    )

    currency: Mapped[str] = mapped_column(Text)
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 6))


class CompanySettings(VersionMixin, TenantMixin, Base):
    """At most one row; without it the first values count (FR-SET-13)."""

    __tablename__ = "company_settings"
    __table_args__ = (
        UniqueConstraint("tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "logo_id"], ["mrp.company_logo.tenant_id", "mrp.company_logo.id"]
        ),
        CheckConstraint("tax_rate BETWEEN 0 AND 100", name="tax_rate"),
        CheckConstraint("quotation_days BETWEEN 1 AND 365", name="quotation_days"),
    )

    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))  # percent
    quotation_days: Mapped[int]  # that a quotation is valid
    # On documents (FR-SET-01).
    name_th: Mapped[str | None] = mapped_column(Text)
    name_en: Mapped[str | None] = mapped_column(Text)
    address_th: Mapped[str | None] = mapped_column(Text)
    address_en: Mapped[str | None] = mapped_column(Text)
    tax_id: Mapped[str | None] = mapped_column(Text)
    branch_code: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    website: Mapped[str | None] = mapped_column(Text)
    logo_id: Mapped[uuid.UUID | None]


class CompanyLogo(TenantMixin, Base):
    """Rows never change: documents that were sent keep the logo of their day."""

    __tablename__ = "company_logo"

    media_type: Mapped[str] = mapped_column(Text)
    content: Mapped[bytes] = mapped_column(LargeBinary)
