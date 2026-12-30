"""Settings of a company. For now: the numbers of its records (FR-SET-04, 12)."""

import asyncio
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, fields
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import pictures
from app.core.access import not_found
from app.core.action_log import changed, record
from app.core.errors import AppError, wrong
from app.core.fields import plain
from app.core.numbers import PREFIXES, Series, change_series, read_series
from app.core.parties import settled_tax
from app.core.tenant_tables import Tenant
from app.core.versions import check_version
from app.integrations import pdf
from app.modules.settings.models import CompanyLogo, CompanySettings, ExchangeRate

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
    # What the company calls itself on documents.
    name_th: str | None = None
    name_en: str | None = None
    address_th: str | None = None
    address_en: str | None = None
    tax_id: str | None = None
    branch_code: str | None = None
    phone: str | None = None
    email: str | None = None
    website: str | None = None
    logo_id: uuid.UUID | None = None
    version: int = 0  # nobody has changed them yet


_LETTERHEAD = (
    "name_th",
    "name_en",
    "address_th",
    "address_en",
    "tax_id",
    "branch_code",
    "phone",
    "email",
    "website",
)
_LOGO_SIZE = (600, 300)  # points; it is printed 5 cm wide at most


def _defaults(row: CompanySettings | None) -> CompanyDefaults:
    if row is None:
        return CompanyDefaults()
    return CompanyDefaults(**{one.name: getattr(row, one.name) for one in fields(CompanyDefaults)})


async def company_settings(db: AsyncSession) -> CompanyDefaults:
    return _defaults((await db.execute(select(CompanySettings))).scalar_one_or_none())


async def letterhead(db: AsyncSession) -> dict[str, Any]:
    """What a document says about the company, as JSON; it is kept with those that are sent."""
    found = await company_settings(db)
    known: dict[str, Any] = {name: getattr(found, name) for name in _LETTERHEAD}
    # only its own row is there
    known["company"] = (await db.execute(select(Tenant.name))).scalar_one()
    known["logo_id"] = str(found.logo_id) if found.logo_id else None
    return known


async def logo(db: AsyncSession, logo_id: uuid.UUID) -> tuple[str, bytes]:
    """(media type, content)"""
    found = (await db.execute(select(CompanyLogo).where(CompanyLogo.id == logo_id))).scalar_one()
    return found.media_type, found.content


async def logo_of(db: AsyncSession, letter: Mapping[str, Any]) -> str | None:
    """The picture on a `letterhead` as an address, for a file."""
    if not letter["logo_id"]:
        return None
    return pdf.data_address(*await logo(db, uuid.UUID(letter["logo_id"])))


async def read_company_settings(
    database: Database,
) -> tuple[CompanyDefaults, tuple[str, bytes] | None]:
    """(the settings, the logo)"""
    async with database.begin() as db:
        found = await company_settings(db)
        return found, await logo(db, found.logo_id) if found.logo_id else None


async def update_company_settings(
    database: Database, version: int, values: dict[str, Any]
) -> tuple[CompanyDefaults, tuple[str, bytes] | None]:
    """`values` has only what changes; `logo` is a `data:` address, or None to take it away."""
    picture = None
    if values.get("logo") is not None:
        try:
            content = pictures.from_address(values["logo"])
            picture = await asyncio.to_thread(pictures.small_picture, content, _LOGO_SIZE)
        except ValueError:
            raise wrong("logo", "not_a_picture") from None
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
            tax = {name: getattr(row, name) for name in ("tax_id", "branch_code")}
            sent = {name: value for name, value in values.items() if name != "logo"}
            wanted = settled_tax({**tax, **sent, "country": "TH"}, sent)
            del wanted["country"]
            for name, value in wanted.items():
                setattr(row, name, value)
            if "logo" in values:
                row.logo_id = None
                if picture is not None:
                    kept = CompanyLogo(media_type=picture[0], content=picture[1])
                    db.add(kept)
                    await db.flush()
                    row.logo_id = kept.id
            await db.flush()
            after = _defaults(row)
            differences: dict[str, Any] = dict(changed(before, _in_words(after)))
            if "logo_id" in differences:
                del differences["logo_id"]
                differences["logo"] = None  # changed
            if differences or version == 0:
                await record(db, "update", "company_settings", row.id, "", differences)
            return after, await logo(db, after.logo_id) if after.logo_id else None
    except IntegrityError:  # somebody else has changed them for the first time just now
        raise AppError(409, "conflict", "error.conflict") from None


def _in_words(found: CompanyDefaults) -> dict[str, Any]:
    known = {name: getattr(found, name) for name in (*_LETTERHEAD, "logo_id")}
    return known | {
        "tax_rate": plain(found.tax_rate),
        "quotation_days": found.quotation_days,
    }
