"""Settings of a company. For now: the numbers of its records (FR-SET-04, 12)."""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.access import not_found
from app.core.action_log import changed, record
from app.core.numbers import PREFIXES, Series, change_series, read_series

type Database = async_sessionmaker[AsyncSession]


async def list_series(database: Database) -> list[tuple[str, Series]]:
    """(kind of record, its series) in a fixed order."""
    async with database.begin() as db:
        return list((await read_series(db)).items())


async def update_series(
    database: Database, kind: str, prefix: str | None, width: int | None, next_number: int | None
) -> Series:
    if kind not in PREFIXES:
        raise not_found()
    async with database.begin() as db:
        series_id, before, after = await change_series(db, kind, prefix, width, next_number)
        if differences := changed(before.settings(), after.settings()):
            await record(db, "update", "number_series", series_id, kind, differences)
        return after
