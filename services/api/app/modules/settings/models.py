"""Settings of a company that have a table of their own."""

from decimal import Decimal

from sqlalchemy import CheckConstraint, Numeric, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.tenant_tables import TenantMixin


class ExchangeRate(TenantMixin, Base):
    """What one unit of a currency is worth in the currency of the company (BR-GEN-004)."""

    __tablename__ = "exchange_rate"
    __table_args__ = (
        UniqueConstraint("tenant_id", "currency"),
        CheckConstraint("rate > 0", name="rate"),
    )

    currency: Mapped[str] = mapped_column(Text)
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 6))
