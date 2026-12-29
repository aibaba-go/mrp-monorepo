"""Endpoints for the settings of a company (FR-SET)."""

from base64 import b64encode
from decimal import Decimal
from typing import Annotated, Any, get_args

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.access import database, requires
from app.core.fields import (
    DECIMAL_TEXT,
    LEFT_OUT,
    Currency,
    Line20,
    Line50,
    Line200,
    Line300,
    Lines500,
)
from app.core.numbers import Series
from app.core.parties import OptionalEmail
from app.core.versions import based_on
from app.modules.settings import service

router = APIRouter(prefix="/api/v1/number-series", tags=["settings"])
Db = Annotated[Any, Depends(database)]


rates_router = APIRouter(prefix="/api/v1/exchange-rates", tags=["settings"])
Rate = Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=6), *DECIMAL_TEXT]


class NumberSeries(BaseModel):
    kind: str = Field(description="Kind of record")
    prefix: str
    width: int
    next_number: int
    example: str = Field(description="What the next record gets")


class NumberSeriesChange(BaseModel):
    """Only what changes: records may take numbers while somebody edits the prefix."""

    prefix: Annotated[str, Field(max_length=10, pattern=r"^[^\s\x00-\x1f\x7f]*$")] | None = None
    width: Annotated[int, Field(ge=1, le=12)] | None = None
    next_number: Annotated[int, Field(ge=1, le=999_999_999_999)] | None = None


def _shown(kind: str, series: Series) -> NumberSeries:
    return NumberSeries(kind=kind, example=series.number(), **series.settings())


@router.get(
    "", operation_id="listNumberSeries", dependencies=[Depends(requires("settings", "read"))]
)
async def list_series(db: Db) -> list[NumberSeries]:
    return [_shown(kind, series) for kind, series in await service.list_series(db)]


@router.patch(
    "/{kind}",
    operation_id="updateNumberSeries",
    dependencies=[Depends(requires("settings", "update"))],
)
async def update_series(kind: str, body: NumberSeriesChange, db: Db) -> NumberSeries:
    series = await service.update_series(db, kind, body.prefix, body.width, body.next_number)
    return _shown(kind, series)


class ExchangeRate(BaseModel):
    currency: Currency
    rate: Rate | None = Field(description="What 1 of it is worth in THB; empty: not known")


class ExchangeRateChange(BaseModel):
    rate: Rate | None


async def _rates(db: Any) -> list[ExchangeRate]:
    known = await service.list_rates(db)
    foreign = [one for one in get_args(Currency) if one != service.OWN_CURRENCY]
    return [ExchangeRate(currency=one, rate=known.get(one)) for one in foreign]


@rates_router.get(
    "", operation_id="listExchangeRates", dependencies=[Depends(requires("costs", "read"))]
)
async def list_rates(db: Db) -> list[ExchangeRate]:
    return await _rates(db)


@rates_router.put(
    "/{currency}",
    operation_id="setExchangeRate",
    dependencies=[Depends(requires("costs", "update"))],
)
async def set_rate(currency: Currency, body: ExchangeRateChange, db: Db) -> list[ExchangeRate]:
    await service.set_rate(db, currency, body.rate)
    return await _rates(db)


company_router = APIRouter(prefix="/api/v1/company-settings", tags=["settings"])
Percent = Annotated[Decimal, Field(ge=0, le=100, decimal_places=2), *DECIMAL_TEXT]
Days = Annotated[int, Field(ge=1, le=365)]


class _Letterhead(BaseModel):
    """What documents say about the company; all of it may be empty."""

    name_th: Line200 | None = None
    name_en: Line200 | None = None
    address_th: Lines500 | None = None
    address_en: Lines500 | None = None
    tax_id: Line50 | None = None
    branch_code: Line20 | None = Field(default=None, description="00000: the head office")
    phone: Line50 | None = None
    email: OptionalEmail = None
    website: Line300 | None = None
    logo: Annotated[str, Field(max_length=2_900_000)] | None = Field(
        default=None, description="A PNG or JPEG of at most 2 MB, as a data: address"
    )


class CompanySettings(_Letterhead):
    tax_rate: Percent = Field(description="Of new documents for customers in Thailand")
    quotation_days: int = Field(description="That a new quotation is valid")
    version: int = Field(description="Send it back as If-Match with a change")


class CompanySettingsChange(_Letterhead):
    """Only the fields that change."""

    tax_rate: Percent = LEFT_OUT
    quotation_days: Days = LEFT_OUT


def _company(found: service.CompanyDefaults, logo: tuple[str, bytes] | None) -> CompanySettings:
    known = {name: getattr(found, name) for name in CompanySettings.model_fields if name != "logo"}
    picture = f"data:{logo[0]};base64,{b64encode(logo[1]).decode()}" if logo else None
    return CompanySettings(**known, logo=picture)


@company_router.get(
    "", operation_id="getCompanySettings", dependencies=[Depends(requires("settings", "read"))]
)
async def get_company_settings(db: Db) -> CompanySettings:
    return _company(*await service.read_company_settings(db))


@company_router.patch(
    "",
    operation_id="updateCompanySettings",
    dependencies=[Depends(requires("settings", "update"))],
)
async def update_company_settings(
    body: CompanySettingsChange, version: Annotated[int, Depends(based_on)], db: Db
) -> CompanySettings:
    values = {name: value for name, value in body if name in body.model_fields_set}
    return _company(*await service.update_company_settings(db, version, values))
