"""Whether stock, bookings and orders of a company agree (FR-INV-18). It only reads: a difference
is an error of the program, which somebody has to understand before it is corrected."""

import logging

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import checks
from app.core.jobs import service as jobs
from app.core.jobs.registry import JobContext
from app.modules.crm import checks as orders
from app.modules.inventory import checks as stock
from app.modules.manufacturing import checks as production
from app.modules.purchasing import checks as purchases
from app.modules.shipping import checks as shipments

logger = logging.getLogger("app.stock_check")
KIND = "stock.check"


async def check(sessionmaker: async_sessionmaker[AsyncSession]) -> list[checks.Difference]:
    """Of the current company; keeps the result."""
    async with sessionmaker.begin() as db:
        found = [
            *await stock.differences(db),
            *await orders.differences(db),
            *await purchases.differences(db),
            *await production.differences(db),
            *await shipments.differences(db),
        ]
        await checks.save(db, found)
    if found:
        # numbers only: names of records do not belong into the log
        logger.error("stock check found differences: %s", checks.counts(found))
    return found


async def run(context: JobContext) -> None:
    await check(context.sessionmaker)
    async with context.sessionmaker.begin() as db:
        await jobs.forget_done(db)  # otherwise each night would leave a row for ever
