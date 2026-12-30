"""Whether stock, bookings and orders of a company agree (FR-INV-18). It only reads: a difference
is an error of the program, which somebody has to understand before it is corrected."""

import logging

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import checks
from app.core.jobs.registry import JobContext
from app.modules.crm.checks import ORDERS
from app.modules.inventory.checks import LOTS
from app.modules.purchasing.checks import EXPECTED

logger = logging.getLogger("app.stock_check")
KIND = "stock.check"


async def check(sessionmaker: async_sessionmaker[AsyncSession]) -> list[checks.Difference]:
    """Of the current company; keeps the result."""
    async with sessionmaker.begin() as db:
        found: list[checks.Difference] = []
        for statement in (LOTS, ORDERS, EXPECTED):
            found += await checks.differences(db, statement)
        await checks.save(db, found)
    if found:
        # numbers only: names of records do not belong into the log
        logger.error("stock check found differences: %s", checks.counts(found))
    return found


async def run(context: JobContext) -> None:
    await check(context.sessionmaker)
