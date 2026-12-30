"""What the nightly check has found (FR-INV-18, 23). The modules know what has to agree, each
for its own tables; `workers/stock_check.py` puts them together."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import DateTime, Executable, UniqueConstraint, func, select
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.fields import plain
from app.core.tenant_tables import TenantMixin

MOST_SHOWN = 100


@dataclass(frozen=True)
class Difference:
    """Two things in a record that should agree. `expected` and `found` are quantities or days."""

    check: str
    record_kind: str
    record_id: str
    name: str
    expected: str | None = None
    found: str | None = None


class StockCheck(TenantMixin, Base):
    """The latest result of the company."""

    __tablename__ = "stock_check"
    __table_args__ = (UniqueConstraint("tenant_id"),)
    needs_record = False  # nobody has done anything

    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    found: Mapped[int]  # all of them; `differences` has the first
    differences: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)


async def differences(db: AsyncSession, *statements: Executable) -> list[Difference]:
    """Each statement has the columns of a Difference, in this order, and sees one moment."""
    found: list[Difference] = []
    for statement in statements:
        for check, kind, record_id, name, *values in (await db.execute(statement)).all():
            found.append(Difference(check, kind, str(record_id), name, *map(_in_words, values)))
    return found


def _in_words(value: Decimal | date | None) -> str | None:
    if isinstance(value, date):
        return value.isoformat()
    return None if value is None else plain(value)


def counts(found: Sequence[Difference]) -> dict[str, int]:
    return dict(sorted(Counter(one.check for one in found).items()))


async def save(db: AsyncSession, found: Sequence[Difference]) -> None:
    shown = [asdict(one) for one in found[:MOST_SHOWN]]
    values = {"checked_at": func.now(), "found": len(found), "differences": shown}
    statement = insert(StockCheck).values(values)
    await db.execute(
        statement.on_conflict_do_update(index_elements=[StockCheck.tenant_id], set_=values)
    )


async def latest(db: AsyncSession) -> StockCheck | None:
    return (await db.execute(select(StockCheck))).scalar_one_or_none()


def has_differences(tenant_id: Any) -> Any:
    """Whether the latest check of this company has found any. The account that signs people in
    can read this and nothing else of the check."""
    differs = (StockCheck.tenant_id == tenant_id) & (StockCheck.found > 0)
    return select(StockCheck.tenant_id).where(differs).exists()
