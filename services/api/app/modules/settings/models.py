"""Settings of a company that have a table of their own."""

from decimal import Decimal

from sqlalchemy import CheckConstraint, Numeric, Text, UniqueConstraint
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
        CheckConstraint("tax_rate BETWEEN 0 AND 100", name="tax_rate"),
        CheckConstraint("quotation_days BETWEEN 1 AND 365", name="quotation_days"),
    )

    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))  # percent
    quotation_days: Mapped[int]  # that a quotation is valid
