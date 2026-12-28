"""Numbers that people see, like CO00012 (FR-SET-04, BR-GEN-006). They may have gaps.

Take a number before the transaction that saves the record: the counter is then locked only for
a moment, and nobody waits for somebody else's save (A-02).
"""

from collections.abc import Awaitable, Callable

from sqlalchemy import BigInteger, CheckConstraint, Text, UniqueConstraint, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.errors import AppError
from app.core.tenant_tables import TenantMixin

DEFAULT_WIDTH = 5
# Kind of record: prefix. Every module adds its kinds here with its first numbered record.
PREFIXES: dict[str, str] = {}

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


async def take_number(database: async_sessionmaker[AsyncSession], kind: str, taken: Taken) -> str:
    """The next free number. `taken` tells whether a record has it already, because somebody
    typed it in; the unique constraint of the table still has the last word."""
    async with database.begin() as db:
        first = insert(NumberSeries).values(kind=kind, prefix=PREFIXES[kind])
        same = [NumberSeries.tenant_id, NumberSeries.kind]
        await db.execute(first.on_conflict_do_nothing(index_elements=same))
        raised = (
            update(NumberSeries)
            .where(NumberSeries.kind == kind)
            .values(next_number=NumberSeries.next_number + 1)
            .returning(NumberSeries.prefix, NumberSeries.width, NumberSeries.next_number - 1)
            .execution_options(synchronize_session=False)
        )
        while True:
            prefix, width, count = (await db.execute(raised)).one()
            number = f"{prefix}{count:0{width}d}"
            if not await taken(db, number):
                return number


async def change_series(
    db: AsyncSession, kind: str, prefix: str, width: int, next_number: int
) -> None:
    """For new records; those that exist keep their number. With the same prefix the counter only
    goes up: a used number never comes back, not even that of a deleted record."""
    before = select(NumberSeries).where(NumberSeries.kind == kind).with_for_update()
    current = (await db.execute(before)).scalar_one_or_none()
    if current is not None and current.prefix == prefix and next_number < current.next_number:
        raise AppError(422, "validation_error", "error.validation", ["next_number"])
    settings = {"prefix": prefix, "width": width, "next_number": next_number}
    statement = insert(NumberSeries).values(kind=kind, **settings)
    same = [NumberSeries.tenant_id, NumberSeries.kind]
    await db.execute(statement.on_conflict_do_update(index_elements=same, set_=settings))
