"""Numbers that people see, like CO00012 (FR-SET-04, BR-GEN-006). They may have gaps.

Take a number before the transaction that saves the record: the counter is then locked only for
a moment, and nobody waits for somebody else's save (A-02).
"""

import uuid
from collections.abc import Awaitable, Callable, Collection
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, Text, UniqueConstraint, select, text, update
from sqlalchemy.dialects.postgresql import JSONB, Insert, insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.errors import wrong
from app.core.tenant_tables import TenantMixin

DEFAULT_WIDTH = 5
# Kind of record: prefix. Every module adds its kinds here with its first numbered record.
PREFIXES: dict[str, str] = {
    "item": "A",
    "item_group": "AG",
    "customer": "CU",
    "inquiry": "IQ",
    "quotation": "QT",
    "customer_order": "CO",
    "bom": "BO",
    "routing": "R",
    "work_center": "WCT",
    "vendor": "V",
    "purchase_order": "PO",
    "manufacturing_order": "MO",
    "shipment": "SH",
    "feedback": "FB",
    "lot": "L",
    "write_off": "WO",
}


@dataclass(frozen=True)
class Series:
    prefix: str
    width: int = DEFAULT_WIDTH
    next_number: int = 1

    def number(self) -> str:
        return f"{self.prefix}{self.next_number:0{self.width}d}"

    def settings(self) -> dict[str, Any]:
        return asdict(self)


_reserved: ContextVar[Collection[str]] = ContextVar("reserved", default=())


@contextmanager
def reserved(numbers: Collection[str]):
    """While this lasts nobody gets one of them automatically: a table that is being imported
    says for what they are."""
    token = _reserved.set(numbers)
    try:
        yield
    finally:
        _reserved.reset(token)


type Taken = Callable[[AsyncSession, str], Awaitable[bool]]


class NumberSeries(TenantMixin, Base):
    """The settings of a company; without a row the defaults count."""

    __tablename__ = "number_series"
    __table_args__ = (
        UniqueConstraint("tenant_id", "kind"),
        CheckConstraint("char_length(prefix) <= 10", name="prefix"),
        CheckConstraint("width BETWEEN 1 AND 12", name="width"),
        CheckConstraint("next_number > 0", name="next_number"),
    )
    needs_record = False  # a counter; the change of the settings is recorded by its use case

    kind: Mapped[str] = mapped_column(Text)
    prefix: Mapped[str] = mapped_column(Text)
    width: Mapped[int] = mapped_column(server_default="5")
    next_number: Mapped[int] = mapped_column(BigInteger, server_default="1")
    # How far the counter was with each earlier prefix, for when somebody goes back to one.
    earlier: Mapped[dict[str, int]] = mapped_column(JSONB, server_default=text("'{}'"))


def _first(kind: str) -> Insert:
    """The row of a kind, if it has none yet."""
    same = [NumberSeries.tenant_id, NumberSeries.kind]
    first = insert(NumberSeries).values(kind=kind, prefix=PREFIXES[kind])
    return first.on_conflict_do_nothing(index_elements=same)


async def take_number(database: async_sessionmaker[AsyncSession], kind: str, taken: Taken) -> str:
    """The next free number. `taken` tells whether a record has it already, because somebody
    typed it in; the unique constraint of the table still has the last word."""
    async with database.begin() as db:
        await db.execute(_first(kind))
        raised = (
            update(NumberSeries)
            .where(NumberSeries.kind == kind)
            .values(next_number=NumberSeries.next_number + 1)
            .returning(NumberSeries.prefix, NumberSeries.width, NumberSeries.next_number - 1)
            .execution_options(synchronize_session=False)
        )
        while True:
            prefix, width, count = (await db.execute(raised)).one()
            number = Series(prefix, width, count).number()
            if number not in _reserved.get() and not await taken(db, number):
                return number


async def read_series(db: AsyncSession) -> dict[str, Series]:
    """By kind of record, also those that nobody has used or changed yet."""
    rows = (await db.execute(select(NumberSeries))).scalars()
    known = {row.kind: Series(row.prefix, row.width, row.next_number) for row in rows}
    return {kind: known.get(kind, Series(prefix)) for kind, prefix in PREFIXES.items()}


async def change_series(
    db: AsyncSession,
    kind: str,
    prefix: str | None = None,
    width: int | None = None,
    next_number: int | None = None,
) -> tuple[uuid.UUID, Series, Series]:
    """(ID, before, after). For new records; those that exist keep their number. With a prefix
    that was used before the counter only goes up: a used number never comes back, not even that
    of a deleted record."""
    await db.execute(_first(kind))
    mine = select(NumberSeries).where(NumberSeries.kind == kind).with_for_update()
    row = (await db.execute(mine)).scalar_one()
    before = Series(row.prefix, row.width, row.next_number)
    row.earlier = {**row.earlier, before.prefix: before.next_number}
    if prefix is not None:
        row.prefix = prefix
    if width is not None:
        row.width = width
    lowest = row.earlier.get(row.prefix, 1)
    if next_number is None:
        next_number = max(before.next_number, lowest)
    if next_number < lowest:
        raise wrong("next_number", "number_used")
    row.next_number = next_number
    await db.flush()
    return row.id, before, Series(row.prefix, row.width, row.next_number)
