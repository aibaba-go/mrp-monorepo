"""Endpoints for quotations (FR-INQ-08 to 15). Costs are left out for those who may not see them,
as all these endpoints have `response_model_exclude_unset`."""

import uuid
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import AwareDatetime, BaseModel, Field

from app.core.access import Access, database, requires
from app.core.fields import (
    DECIMAL_TEXT,
    LEFT_OUT,
    Code,
    Currency,
    Line100,
    Line200,
    Notes,
    Positive,
    Quantity,
)
from app.core.lists import Listing, Page
from app.core.once import Submission, submission
from app.core.parties import PaymentDays, PaymentFrom, RequiredLine
from app.core.versions import based_on
from app.domain.sales import Sums
from app.modules.crm import quotations as service
from app.modules.crm.schemas import DocumentLanguage, Percent, Requirement

router = APIRouter(prefix="/api/v1/quotations", tags=["quotations"])
Db = Annotated[Any, Depends(database)]
BasedOn = Annotated[int, Depends(based_on)]
Sent = Annotated[Submission, Depends(submission)]
Reader = Annotated[Access, Depends(requires("quotations", "read"))]
Creator = Annotated[Access, Depends(requires("quotations", "create"))]
Editor = Annotated[Access, Depends(requires("quotations", "update"))]
Remover = Annotated[Access, Depends(requires("quotations", "delete"))]

Status = Literal["draft", "sent", "accepted", "rejected", "replaced"]
Amount = Annotated[Decimal, *DECIMAL_TEXT]
# Below zero when it costs more than the customer pays.
Margin = Annotated[str, Field(pattern=r"^-?[0-9]+(\.[0-9])?$", examples=["28.6"])]


# ---- what is sent


class QuotationPriceIn(BaseModel):
    quantity: Positive
    price: Quantity | None = Field(default=None, description="Of one; needed before it is sent")


class QuotationLineIn(BaseModel):
    description: Requirement
    item_id: uuid.UUID | None = None
    unit_id: uuid.UUID | None = Field(
        default=None, description="Needed without an item, which has its own"
    )
    discount: Percent = Decimal(0)
    prices: Annotated[list[QuotationPriceIn], Field(min_length=1, max_length=5)]


QuotationLines = Annotated[list[QuotationLineIn], Field(max_length=service.MOST_LINES)]


class NewQuotation(BaseModel):
    """For an inquiry, or for a customer; all else comes from them and can be changed then."""

    inquiry_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = Field(default=None, description="Needed without an inquiry")
    title: RequiredLine | None = Field(default=None, description="Needed without an inquiry")


class QuotationChange(BaseModel):
    """Only the fields that change, of a draft; `lines` are all of them."""

    code: Code = LEFT_OUT
    title: RequiredLine = LEFT_OUT
    manager_id: uuid.UUID | None = None
    currency: Currency = LEFT_OUT
    language: DocumentLanguage = LEFT_OUT
    tax_rate: Percent = LEFT_OUT
    discount: Percent = LEFT_OUT
    valid_until: date | None = None
    payment_days: PaymentDays | None = None
    payment_from: PaymentFrom = LEFT_OUT
    contact_name: Line100 | None = None
    delivery: Line200 | None = None
    notes: Notes | None = None
    lines: QuotationLines = LEFT_OUT


class QuotationAcceptance(BaseModel):
    chosen: Annotated[list[uuid.UUID], Field(max_length=service.MOST_LINES)] = Field(
        default=[], description="Prices: one of each line that has several"
    )


class QuotationRejection(BaseModel):
    reason: RequiredLine


class LineToCalculate(BaseModel):
    item_id: uuid.UUID | None = None
    discount: Percent = Decimal(0)
    prices: Annotated[list[QuotationPriceIn], Field(min_length=1, max_length=5)]


class QuotationToCalculate(BaseModel):
    currency: Currency
    discount: Percent
    tax_rate: Percent
    lines: Annotated[list[LineToCalculate], Field(max_length=service.MOST_LINES)]
    markup: Annotated[Decimal, Field(ge=0, le=1000, decimal_places=2), *DECIMAL_TEXT] | None = (
        Field(default=None, description="Percent on the costs, for proposed prices")
    )


# ---- what comes back


class QuotationTotals(BaseModel):
    lines_total: Amount
    discount: Amount
    net: Amount
    tax: Amount
    gross: Amount


class PriceCosts(BaseModel):
    unit_cost: Amount | None = Field(default=None, description="In THB; empty: not known")
    cost_complete: bool | None = Field(
        default=None, description="False: some costs are not known, and not in the sum"
    )
    without_routing: bool | None = Field(
        default=None, description="Something is made without a routing, and so costs no work"
    )
    margin: Margin | None = Field(default=None, description="Percent of the price")


class QuotationPrice(PriceCosts):
    id: uuid.UUID
    quantity: Positive
    price: Quantity | None
    amount: Amount | None
    chosen: bool


class QuotationLine(BaseModel):
    description: str
    item_id: uuid.UUID | None
    item_code: str | None
    item_name: str | None
    item_state: str | None
    item_source: str | None
    unit_id: uuid.UUID
    unit_name: str
    discount: Percent
    bom_revision: int | None = Field(description="Of the BOM, when it was sent")
    prices: list[QuotationPrice]


class QuotationContent(BaseModel):
    number: int
    status: Status
    is_expired: bool
    currency: Currency
    language: DocumentLanguage
    tax_rate: Percent
    discount: Percent
    valid_until: date | None
    payment_days: int | None
    payment_from: PaymentFrom
    contact_name: str | None
    delivery: str | None
    notes: str | None
    reject_reason: str | None
    sent_at: AwareDatetime | None
    lines: list[QuotationLine]
    totals: QuotationTotals | None = Field(
        description="Only when each line has one quantity that counts"
    )


class QuotationVersionSummary(BaseModel):
    number: int
    status: Status
    sent_at: AwareDatetime | None
    reject_reason: str | None


class QuotationInList(BaseModel):
    id: uuid.UUID
    code: str
    title: str
    customer_id: uuid.UUID
    customer_name: str
    number: int = Field(description="Of the current version")
    status: Status
    is_expired: bool
    currency: Currency
    gross: Amount | None
    valid_until: date | None
    manager_id: uuid.UUID | None
    manager_name: str | None
    deleted: bool


class QuotationDetails(QuotationContent):
    """With the content of the current version."""

    id: uuid.UUID
    code: str
    title: str
    customer_id: uuid.UUID
    customer_code: str
    customer_name: str
    inquiry_id: uuid.UUID | None
    inquiry_code: str | None
    manager_id: uuid.UUID | None
    manager_name: str | None
    deleted: bool
    versions: list[QuotationVersionSummary] = Field(description="All of them, the newest first")
    version: int = Field(description="Send it back as If-Match with a change")


class CalculatedPrice(PriceCosts):
    amount: Amount | None
    suggested: Amount | None = None
    lead_time_days: int | None = None
    lead_time_complete: bool | None = None


class CalculatedLine(BaseModel):
    prices: list[CalculatedPrice]


class QuotationCalculation(BaseModel):
    lines: list[CalculatedLine]
    totals: QuotationTotals | None
    rate_missing: bool = Field(
        default=False, description="No exchange rate: neither margins nor proposed prices"
    )


def _sees_costs(actor: Access) -> bool:
    return "costs:read" in actor.permissions


def _totals(sums: Sums | None) -> QuotationTotals | None:
    return QuotationTotals(**vars(sums)) if sums else None


def _margin(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _content(view: service.VersionView, actor: Access) -> dict[str, Any]:
    version = view.version
    own = {
        name: getattr(version, name)
        for name in QuotationContent.model_fields
        if hasattr(version, name)
    }

    def costs(line: service.LineView, one: Any) -> dict[str, Any]:
        if not _sees_costs(actor) or version.status == "draft":
            return {}
        margin = _margin(view.margin(line, one))
        return {
            "unit_cost": one.unit_cost,
            "cost_complete": one.cost_complete,
            "without_routing": one.without_routing,
            "margin": margin,
        }

    lines = [
        QuotationLine(
            description=line.line.description,
            item_id=line.line.item_id,
            item_code=line.item.code if line.item else None,
            item_name=line.item.name if line.item else None,
            item_state=line.item.state if line.item else None,
            item_source=line.item.source if line.item else None,
            unit_id=line.line.unit_id,
            unit_name=line.unit_name,
            discount=line.line.discount,
            bom_revision=line.line.bom_revision,
            prices=[
                QuotationPrice(
                    id=one.id,
                    quantity=one.quantity,
                    price=one.price,
                    amount=view.amount(line, one),
                    chosen=one.chosen,
                    **costs(line, one),
                )
                for one in line.prices
            ],
        )
        for line in view.lines
    ]
    return own | {
        "is_expired": view.is_expired,
        "lines": lines,
        "totals": _totals(view.sums),
    }


def _shown(view: service.QuotationView, actor: Access) -> QuotationDetails:
    quotation, customer, inquiry = view.quotation, view.customer, view.inquiry
    return QuotationDetails(
        **_content(view.current, actor),
        id=quotation.id,
        code=quotation.code,
        title=quotation.title,
        customer_id=customer.id,
        customer_code=customer.code,
        customer_name=customer.name,
        inquiry_id=quotation.inquiry_id,
        inquiry_code=inquiry.code if inquiry else None,
        manager_id=quotation.manager_id,
        manager_name=view.manager_name,
        deleted=quotation.deleted_at is not None,
        versions=[
            QuotationVersionSummary(
                number=one.number,
                status=_status(one.status),
                sent_at=one.sent_at,
                reject_reason=one.reject_reason,
            )
            for one in view.versions
        ],
        version=quotation.version,
    )


def _status(status: str) -> Any:
    return status


def _lines(lines: list[QuotationLineIn] | list[LineToCalculate]) -> list[dict[str, Any]]:
    return [{**dict(line), "prices": [dict(one) for one in line.prices]} for line in lines]


@router.get("", operation_id="listQuotations")
async def list_quotations(
    reader: Reader,
    db: Db,
    listing: Listing,
    status: Status | None = None,
    manager_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    inquiry_id: uuid.UUID | None = None,
    deleted: bool = False,
) -> Page[QuotationInList]:
    wanted = service.QuotationFilter(status, manager_id, customer_id, inquiry_id, deleted)
    rows, total, more = await service.list_page(db, listing, wanted)
    return Page(
        items=[
            QuotationInList(
                id=row.quotation.id,
                code=row.quotation.code,
                title=row.quotation.title,
                customer_id=row.customer.id,
                customer_name=row.customer.name,
                number=row.version.number,
                status=_status(row.version.status),
                is_expired=service.is_expired(row.version),
                currency=_status(row.version.currency),
                gross=row.version.gross,
                valid_until=row.version.valid_until,
                manager_id=row.quotation.manager_id,
                manager_name=row.manager_name,
                deleted=row.quotation.deleted_at is not None,
            )
            for row in rows
        ],
        page=listing.page,
        page_size=listing.page_size,
        total=total,
        more=more,
    )


@router.post("", operation_id="createQuotation", status_code=201, response_model_exclude_unset=True)
async def create_quotation(
    body: NewQuotation, actor: Creator, sent: Sent, db: Db
) -> QuotationDetails:
    view = await service.create(
        db,
        sent,
        customer_id=body.customer_id,
        inquiry_id=body.inquiry_id,
        title=body.title,
        manager_id=actor.membership_id,
    )
    return _shown(view, actor)


@router.post("/calculate", operation_id="calculateQuotation", response_model_exclude_unset=True)
async def calculate(body: QuotationToCalculate, actor: Reader, db: Db) -> QuotationCalculation:
    """What the content of a quotation comes to, without saving it."""
    sees = _sees_costs(actor)
    found = await service.calculate(
        db,
        currency=body.currency,
        discount=body.discount,
        tax_rate=body.tax_rate,
        lines=_lines(body.lines),
        markup=body.markup,
        with_costs=sees,
    )

    def costs(one: service.CalculatedPrice) -> Mapping[str, Any]:
        if not sees or one.cost is None:
            return {}
        return {
            "unit_cost": one.cost.per_piece,
            "cost_complete": one.cost.complete,
            "without_routing": one.cost.without_routing,
            "lead_time_days": one.cost.lead_time_days,
            "lead_time_complete": one.cost.lead_time_complete,
            "margin": _margin(one.margin),
            "suggested": one.suggested,
        }

    lines = [
        CalculatedLine(prices=[CalculatedPrice(amount=one.amount, **costs(one)) for one in prices])
        for prices in found.lines
    ]
    missing = {"rate_missing": not found.rate_known} if sees else {}
    return QuotationCalculation(lines=lines, totals=_totals(found.sums), **missing)


@router.get("/{quotation_id}", operation_id="getQuotation", response_model_exclude_unset=True)
async def get_quotation(quotation_id: uuid.UUID, reader: Reader, db: Db) -> QuotationDetails:
    return _shown(await service.get(db, quotation_id), reader)


@router.get(
    "/{quotation_id}/versions/{number}",
    operation_id="getQuotationVersion",
    response_model_exclude_unset=True,
)
async def get_version(
    quotation_id: uuid.UUID, number: int, reader: Reader, db: Db
) -> QuotationContent:
    view = await service.get_version(db, quotation_id, number)
    return QuotationContent(**_content(view, reader))


@router.get(
    "/{quotation_id}/versions/{number}/document",
    operation_id="getQuotationDocument",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}, "description": "The PDF"}},
)
async def get_document(quotation_id: uuid.UUID, number: int, reader: Reader, db: Db) -> Response:
    """For the customer, in the language of the version. It has no costs."""
    name, content = await service.document(db, quotation_id, number)
    headers = {"Content-Disposition": f'inline; filename="{name}"', "Cache-Control": "no-store"}
    return Response(content, media_type="application/pdf", headers=headers)


@router.patch("/{quotation_id}", operation_id="updateQuotation", response_model_exclude_unset=True)
async def update_quotation(
    quotation_id: uuid.UUID, body: QuotationChange, actor: Editor, version: BasedOn, db: Db
) -> QuotationDetails:
    values = {name: value for name, value in body if name in body.model_fields_set}
    if "lines" in values:
        values["lines"] = _lines(values["lines"])
    return _shown(await service.update(db, quotation_id, version, values), actor)


@router.post(
    "/{quotation_id}/send", operation_id="sendQuotation", response_model_exclude_unset=True
)
async def send(
    quotation_id: uuid.UUID, actor: Editor, version: BasedOn, db: Db
) -> QuotationDetails:
    """Marks the draft as sent; from then on it cannot be changed."""
    return _shown(await service.send(db, quotation_id, version), actor)


@router.post(
    "/{quotation_id}/accept", operation_id="acceptQuotation", response_model_exclude_unset=True
)
async def accept(
    quotation_id: uuid.UUID, body: QuotationAcceptance, actor: Editor, version: BasedOn, db: Db
) -> QuotationDetails:
    return _shown(await service.accept(db, quotation_id, version, body.chosen), actor)


@router.post(
    "/{quotation_id}/reject", operation_id="rejectQuotation", response_model_exclude_unset=True
)
async def reject(
    quotation_id: uuid.UUID, body: QuotationRejection, actor: Editor, version: BasedOn, db: Db
) -> QuotationDetails:
    return _shown(await service.reject(db, quotation_id, version, body.reason), actor)


@router.post(
    "/{quotation_id}/reopen", operation_id="reopenQuotation", response_model_exclude_unset=True
)
async def reopen(
    quotation_id: uuid.UUID, actor: Editor, version: BasedOn, db: Db
) -> QuotationDetails:
    """Takes back that it was accepted or rejected."""
    return _shown(await service.reopen(db, quotation_id, version), actor)


@router.post(
    "/{quotation_id}/versions",
    operation_id="createQuotationVersion",
    response_model_exclude_unset=True,
)
async def new_version(
    quotation_id: uuid.UUID, actor: Editor, version: BasedOn, db: Db
) -> QuotationDetails:
    return _shown(await service.new_version(db, quotation_id, version), actor)


@router.delete(
    "/{quotation_id}/draft",
    operation_id="discardQuotationDraft",
    response_model_exclude_unset=True,
)
async def discard_draft(
    quotation_id: uuid.UUID, actor: Editor, version: BasedOn, db: Db
) -> QuotationDetails:
    """Gives up a new version that was not sent."""
    return _shown(await service.discard_draft(db, quotation_id, version), actor)


@router.delete("/{quotation_id}", operation_id="deleteQuotation", status_code=204)
async def delete_quotation(
    quotation_id: uuid.UUID, actor: Remover, version: BasedOn, db: Db
) -> None:
    await service.delete(db, quotation_id, version)


@router.post(
    "/{quotation_id}/restore", operation_id="restoreQuotation", response_model_exclude_unset=True
)
async def restore_quotation(
    quotation_id: uuid.UUID, actor: Remover, version: BasedOn, db: Db
) -> QuotationDetails:
    return _shown(await service.restore(db, quotation_id, version), actor)
