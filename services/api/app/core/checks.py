"""What the nightly check has found (FR-INV-18, 23). The modules know what has to agree, each
for its own tables; `workers/stock_check.py` puts them together."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, UniqueConstraint, func, select, text
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.tenant_tables import TenantMixin

MOST_SHOWN = 100


@dataclass(frozen=True)
class Difference:
    """Two things in a record that should agree. Quantities are texts, as in all JSON."""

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


async def differences(db: AsyncSession, statement: str) -> list[Difference]:
    """`statement` has the columns of a Difference, in this order."""
    rows = (await db.execute(text(statement))).all()
    return [Difference(row[0], row[1], str(row[2]), *row[3:]) for row in rows]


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
