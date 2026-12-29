"""Settings of a company. For now: the numbers of its records (FR-SET-04, 12)."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.access import not_found
from app.core.action_log import changed, record
from app.core.errors import AppError
from app.core.fields import plain
from app.core.numbers import PREFIXES, Series, change_series, read_series
from app.core.versions import check_version
from app.modules.settings.models import CompanySettings, ExchangeRate

type Database = async_sessionmaker[AsyncSession]

OWN_CURRENCY = "THB"  # until a company can choose its own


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


# ---- exchange rates


async def rates(db: AsyncSession) -> dict[str, Decimal]:
    """By currency: what one unit is worth in the currency of the company, which is 1 itself.
    Currencies without a rate are not there (FR-CST-06)."""
    found = await db.execute(select(ExchangeRate))
    return {OWN_CURRENCY: Decimal(1)} | {row.currency: row.rate for row in found.scalars()}


async def list_rates(database: Database) -> dict[str, Decimal]:
    async with database.begin() as db:
        return await rates(db)


async def set_rate(database: Database, currency: str, rate: Decimal | None) -> None:
    """None takes the rate away."""
    if currency == OWN_CURRENCY:
        raise not_found()
    try:
        async with database.begin() as db:
            mine = select(ExchangeRate).where(ExchangeRate.currency == currency).with_for_update()
            row = (await db.execute(mine)).scalar_one_or_none()
            before = row.rate if row else None
            if before == rate:
                return
            if row is None:
                assert rate is not None  # it differs from None
                row = ExchangeRate(currency=currency, rate=rate)
                db.add(row)
            elif rate is None:
                await db.delete(row)
            else:
                row.rate = rate
            await db.flush()
            both = (before and plain(before), rate and plain(rate))
            await record(db, "update", "exchange_rate", row.id, currency, {"rate": both})
    except IntegrityError:  # somebody else has entered the first one at the same moment
        raise AppError(409, "conflict", "error.conflict") from None


# ---- what new documents begin with


@dataclass(frozen=True)
class CompanyDefaults:
    tax_rate: Decimal = Decimal(7)
    quotation_days: int = 30
    version: int = 0  # nobody has changed them yet


def _defaults(row: CompanySettings | None) -> CompanyDefaults:
    if row is None:
        return CompanyDefaults()
    return CompanyDefaults(row.tax_rate, row.quotation_days, row.version)


async def company_settings(db: AsyncSession) -> CompanyDefaults:
    return _defaults((await db.execute(select(CompanySettings))).scalar_one_or_none())


async def read_company_settings(database: Database) -> CompanyDefaults:
    async with database.begin() as db:
        return await company_settings(db)


async def update_company_settings(
    database: Database, version: int, values: dict[str, Any]
) -> CompanyDefaults:
    """`values` has only what changes."""
    try:
        async with database.begin() as db:
            mine = select(CompanySettings).with_for_update()
            row = (await db.execute(mine)).scalar_one_or_none()
            before = _in_words(_defaults(row))
            if row is None:
                if version != 0:
                    raise AppError(409, "conflict", "error.conflict")
                first = CompanyDefaults()
                row = CompanySettings(tax_rate=first.tax_rate, quotation_days=first.quotation_days)
                db.add(row)
            else:
                await check_version(db, "company_settings", row, version)
            for name, value in values.items():
                setattr(row, name, value)
            await db.flush()
            after = _defaults(row)
            differences = changed(before, _in_words(after))
            if differences or version == 0:
                await record(db, "update", "company_settings", row.id, "", differences)
            return after
    except IntegrityError:  # somebody else has changed them for the first time just now
        raise AppError(409, "conflict", "error.conflict") from None


def _in_words(found: CompanyDefaults) -> dict[str, Any]:
    return {"tax_rate": plain(found.tax_rate), "quotation_days": found.quotation_days}
