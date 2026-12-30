"""Endpoints for customer orders (FR-SAL). Who may not see prices gets the orders without them, as
all these endpoints have `response_model_exclude_unset`, and cannot change them."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import AwareDatetime, BaseModel, Field

from app.core.access import Access, database, requires
from app.core.errors import AppError
from app.core.fields import (
    LEFT_OUT,
    Code,
    Currency,
    Line100,
    Line200,
    Notes,
    Positive,
    Quantity,
)
from app.core.files import PDF, pdf_answer
from app.core.lists import Listing, Page
from app.core.once import Submission, submission
from app.core.parties import PaymentDays, PaymentFrom
from app.core.versions import based_on
from app.domain.sales import Sums
from app.modules.crm import orders as service
from app.modules.crm.quotation_router import Amount, QuotationTotals
from app.modules.crm.schemas import DocumentLanguage, Percent, Requirement

router = APIRouter(prefix="/api/v1/customer-orders", tags=["customer-orders"])
Db = Annotated[Any, Depends(database)]
BasedOn = Annotated[int, Depends(based_on)]
Sent = Annotated[Submission, Depends(submission)]
Reader = Annotated[Access, Depends(requires("customer_orders", "read"))]


def _with_prices(action: str) -> Any:
    allowed = requires("customer_orders", action)

    async def check(actor: Annotated[Access, Depends(allowed)]) -> Access:
        if not _sees_prices(actor):
            raise AppError(403, "forbidden", "error.forbidden")
        return actor

    return check


def _sees_prices(actor: Access) -> bool:
    return "prices:read" in actor.permissions


async def _may_book(actor: Reader) -> Access:
    """Those who sell, and those who look after the goods; prices do not matter here."""
    if not actor.permissions & {"customer_orders:update", "stock:update"}:
        raise AppError(403, "forbidden", "error.forbidden")
    return actor


Booker = Annotated[Access, Depends(_may_book)]
PriceReader = Annotated[Access, Depends(_with_prices("read"))]
Creator = Annotated[Access, Depends(_with_prices("create"))]
Editor = Annotated[Access, Depends(_with_prices("update"))]
Remover = Annotated[Access, Depends(_with_prices("delete"))]

# A little longer than the ones of the table: they also tell about the goods (BR-SAL-008, 013).
Status = Literal["draft", "confirmed", "preparing", "ready", "shipped", "closed", "canceled"]
LineGoods = Literal[
    "not_booked", "missing", "delayed", "possibly_delayed", "expected", "ready", "shipped"
]


# ---- what is sent


class LineToCalculate(BaseModel):
    quantity: Positive
    price: Quantity | None = Field(default=None, description="Needed before it is confirmed")
    discount: Percent = Decimal(0)


class OrderLineIn(LineToCalculate):
    id: uuid.UUID | None = Field(default=None, description="Of a line that is there already")
    description: Requirement
    item_id: uuid.UUID | None = None
    unit_id: uuid.UUID | None = Field(
        default=None, description="Needed without an item, which has its own"
    )
    deliver_on: date | None = Field(default=None, description="Empty: that of the order")


OrderLines = Annotated[list[OrderLineIn], Field(max_length=service.MOST_LINES)]


class NewCustomerOrder(BaseModel):
    """One of the three; all else comes from there and can be changed then."""

    customer_id: uuid.UUID | None = None
    quotation_id: uuid.UUID | None = Field(default=None, description="An accepted one")
    copy_of_id: uuid.UUID | None = Field(default=None, description="Another order")


class CustomerOrderChange(BaseModel):
    """Only the fields that change; `lines` are all of them."""

    code: Code = LEFT_OUT
    customer_reference: Line100 | None = None
    manager_id: uuid.UUID | None = None
    contact_name: Line100 | None = None
    currency: Currency = LEFT_OUT
    language: DocumentLanguage = LEFT_OUT
    tax_rate: Percent = LEFT_OUT
    discount: Percent = LEFT_OUT
    deliver_on: date | None = None
    delivery_terms: Line200 | None = None
    shipping_address: Notes | None = None
    payment_days: PaymentDays | None = None
    payment_from: PaymentFrom = LEFT_OUT
    notes: Notes | None = None
    internal_notes: Notes | None = None
    lines: OrderLines = LEFT_OUT


class OrderToCalculate(BaseModel):
    currency: Currency
    discount: Percent
    tax_rate: Percent
    lines: Annotated[list[LineToCalculate], Field(max_length=service.MOST_LINES)]


class OrderBooking(BaseModel):
    """What is there goes to the order, and what is not there is a gap."""

    line_id: uuid.UUID | None = Field(default=None, description="Empty: all lines")


class LotForLine(BaseModel):
    line_id: uuid.UUID
    lot_id: uuid.UUID
    quantity: Positive


class OrderRelease(BaseModel):
    line_id: uuid.UUID | None = Field(default=None, description="Empty: all lines")
    booking_id: uuid.UUID | None = Field(default=None, description="Empty: everything of them")


# ---- what comes back


class KeptGoods(BaseModel):
    id: uuid.UUID = Field(description="Of the booking")
    lot_id: uuid.UUID
    lot_code: str
    location_code: str
    expected_on: date | None = Field(description="Empty: it is there")
    quantity: Positive


class CustomerOrderLine(BaseModel):
    id: uuid.UUID
    description: str
    item_id: uuid.UUID | None
    item_code: str | None
    item_name: str | None
    item_state: str | None
    item_source: str | None
    unit_id: uuid.UUID
    unit_name: str
    quantity: Positive
    discount: Percent
    deliver_on: date | None
    bom_id: uuid.UUID | None
    bom_code: str | None
    bom_revision: int | None = Field(description="Of the BOM, since the order was confirmed")
    bom_is_current: bool = Field(description="False: the BOM has changed since, or was deleted")
    goods: LineGoods | None = Field(description="Empty for what is not kept in stock")
    shipped: Amount
    booked: Amount
    unbooked: Amount = Field(description="So many can still be booked")
    missing: Amount = Field(description="What it waits for")
    bookings: list[KeptGoods]
    price: Quantity | None = Field(default=None, description="Only for those who may see prices")
    amount: Amount | None = None


class CustomerOrderInList(BaseModel):
    id: uuid.UUID
    code: str
    customer_id: uuid.UUID
    customer_name: str
    customer_reference: str | None
    status: Status
    deliver_on: date | None
    is_overdue: bool
    stocked_lines: int = Field(description="Of a confirmed order: lines that need goods")
    booked_lines: int = Field(description="Those of them whose goods are all booked")
    ready_lines: int = Field(description="Those of them whose goods are all there")
    currency: Currency
    gross: Amount | None = Field(default=None, description="Only for those who may see prices")
    manager_id: uuid.UUID | None
    manager_name: str | None
    deleted: bool


class CustomerOrderDetails(BaseModel):
    id: uuid.UUID
    code: str
    customer_id: uuid.UUID
    customer_code: str
    customer_name: str
    customer_reference: str | None
    quotation_id: uuid.UUID | None
    quotation_code: str | None
    quotation_number: int | None = Field(description="The version of the quotation")
    status: Status
    is_overdue: bool
    confirmed_at: AwareDatetime | None
    closed_at: AwareDatetime | None
    manager_id: uuid.UUID | None
    manager_name: str | None
    contact_name: str | None
    currency: Currency
    language: DocumentLanguage
    tax_rate: Percent
    discount: Percent
    deliver_on: date | None
    delivery_terms: str | None
    shipping_address: str | None
    payment_days: int | None
    payment_from: PaymentFrom
    notes: str | None
    internal_notes: str | None
    lines: list[CustomerOrderLine]
    totals: QuotationTotals | None = Field(
        default=None, description="Not while a price is missing, or for who may not see prices"
    )
    deleted: bool
    version: int = Field(description="Send it back as If-Match with a change")


class OrderCalculation(BaseModel):
    amounts: list[Amount | None]
    totals: QuotationTotals | None


def _any(value: str | None) -> Any:
    return value


def _totals(sums: Sums | None) -> QuotationTotals | None:
    return QuotationTotals(**vars(sums)) if sums else None


def _line(view: service.OrderView, one: service.LineView, *, prices: bool) -> CustomerOrderLine:
    line, item, bom = one.line, one.item, one.bom
    seen: dict[str, Any] = {"price": line.price, "amount": view.amount(line)} if prices else {}
    return CustomerOrderLine(
        id=line.id,
        description=line.description,
        item_id=line.item_id,
        item_code=item.code if item else None,
        item_name=item.name if item else None,
        item_state=item.state if item else None,
        item_source=item.source if item else None,
        unit_id=line.unit_id,
        unit_name=one.unit_name,
        quantity=line.quantity,
        discount=line.discount,
        deliver_on=line.deliver_on,
        bom_id=line.bom_id,
        bom_code=bom.code if bom else None,
        bom_revision=line.bom_revision,
        bom_is_current=bom is None or (not bom.deleted and bom.revision == line.bom_revision),
        goods=_any(one.state),
        shipped=line.shipped,
        booked=one.goods.booked,
        unbooked=max(one.open - one.goods.booked, Decimal(0)),
        missing=one.goods.missing,
        bookings=[
            KeptGoods(
                id=kept.booking.id,
                lot_id=kept.booking.lot_id,
                lot_code=kept.lot_code,
                location_code=kept.location_code,
                expected_on=kept.expected_on,
                quantity=kept.booking.quantity,
            )
            for kept in one.goods.kept
            if kept.booking.lot_id is not None
        ],
        **seen,
    )


def _shown(view: service.OrderView, reader: Access) -> CustomerOrderDetails:
    order, customer = view.order, view.customer
    prices = _sees_prices(reader)
    own = {
        name: getattr(order, name)
        for name in CustomerOrderDetails.model_fields
        if hasattr(order, name)
    } | {"status": order.state}
    seen: dict[str, Any] = {"totals": _totals(view.sums)} if prices else {}
    return CustomerOrderDetails(
        **own,
        customer_code=customer.code,
        customer_name=customer.name,
        quotation_code=view.quotation_code,
        manager_name=view.manager_name,
        is_overdue=service.is_overdue(order),
        lines=[_line(view, one, prices=prices) for one in view.lines],
        deleted=order.deleted_at is not None,
        **seen,
    )


def _row(row: service.ListedOrder, reader: Access) -> CustomerOrderInList:
    order = row.order
    seen: dict[str, Any] = {"gross": order.gross} if _sees_prices(reader) else {}
    return CustomerOrderInList(
        id=order.id,
        code=order.code,
        customer_id=order.customer_id,
        customer_name=row.customer.name,
        customer_reference=order.customer_reference,
        status=_any(order.state),
        deliver_on=order.deliver_on,
        is_overdue=service.is_overdue(order),
        stocked_lines=row.stocked_lines,
        booked_lines=row.booked_lines,
        ready_lines=row.ready_lines,
        currency=_any(order.currency),
        manager_id=order.manager_id,
        manager_name=row.manager_name,
        deleted=order.deleted_at is not None,
        **seen,
    )


@router.get("", operation_id="listCustomerOrders", response_model_exclude_unset=True)
async def list_orders(
    reader: Reader,
    db: Db,
    listing: Listing,
    status: Annotated[
        Status | None, Field(description="Left out: all but the canceled ones")
    ] = None,
    manager_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    quotation_id: uuid.UUID | None = None,
    deleted: bool = False,
) -> Page[CustomerOrderInList]:
    wanted = service.OrderFilter(status, manager_id, customer_id, quotation_id, deleted)
    rows, total, more = await service.list_page(db, listing, wanted)
    return Page(
        items=[_row(row, reader) for row in rows],
        page=listing.page,
        page_size=listing.page_size,
        total=total,
        more=more,
    )


@router.post(
    "", operation_id="createCustomerOrder", status_code=201, response_model_exclude_unset=True
)
async def create_order(
    body: NewCustomerOrder, actor: Creator, sent: Sent, db: Db
) -> CustomerOrderDetails:
    if body.quotation_id is not None and "quotations:read" not in actor.permissions:
        raise AppError(403, "forbidden", "error.forbidden")
    view = await service.create(db, sent, **body.model_dump(), manager_id=actor.membership_id)
    return _shown(view, actor)


@router.post("/calculate", operation_id="calculateCustomerOrder")
async def calculate(body: OrderToCalculate, actor: Editor) -> OrderCalculation:
    """What the content of an order comes to, without saving it."""
    amounts, sums = service.calculate(
        currency=body.currency,
        discount=body.discount,
        tax_rate=body.tax_rate,
        lines=[dict(line) for line in body.lines],
    )
    return OrderCalculation(amounts=amounts, totals=_totals(sums))


@router.get("/{order_id}", operation_id="getCustomerOrder", response_model_exclude_unset=True)
async def get_order(order_id: uuid.UUID, reader: Reader, db: Db) -> CustomerOrderDetails:
    return _shown(await service.get(db, order_id), reader)


@router.get(
    "/{order_id}/document",
    operation_id="getCustomerOrderDocument",
    response_class=Response,
    responses=PDF,
)
async def get_document(order_id: uuid.UUID, reader: PriceReader, db: Db) -> Response:
    """The confirmation for the customer, in the language of the order."""
    name, content = await service.document(db, order_id)
    return pdf_answer(name, content)


@router.patch("/{order_id}", operation_id="updateCustomerOrder", response_model_exclude_unset=True)
async def update_order(
    order_id: uuid.UUID, body: CustomerOrderChange, actor: Editor, version: BasedOn, db: Db
) -> CustomerOrderDetails:
    values = {name: value for name, value in body if name in body.model_fields_set}
    if "lines" in values:
        values["lines"] = [dict(line) for line in body.lines]
    return _shown(await service.update(db, order_id, version, values), actor)


@router.post(
    "/{order_id}/confirm", operation_id="confirmCustomerOrder", response_model_exclude_unset=True
)
async def confirm(
    order_id: uuid.UUID, actor: Editor, version: BasedOn, db: Db
) -> CustomerOrderDetails:
    """From now on each line has its BOM and the version of it."""
    return _shown(await service.confirm(db, order_id, version), actor)


@router.post(
    "/{order_id}/reopen", operation_id="reopenCustomerOrder", response_model_exclude_unset=True
)
async def reopen(
    order_id: uuid.UUID, actor: Editor, version: BasedOn, db: Db
) -> CustomerOrderDetails:
    """Back to a draft."""
    return _shown(await service.reopen(db, order_id, version), actor)


@router.post(
    "/{order_id}/current-boms",
    operation_id="useCurrentBomsOfCustomerOrder",
    response_model_exclude_unset=True,
)
async def use_current_boms(
    order_id: uuid.UUID, actor: Editor, version: BasedOn, db: Db
) -> CustomerOrderDetails:
    return _shown(await service.use_current_boms(db, order_id, version), actor)


@router.post(
    "/{order_id}/book", operation_id="bookCustomerOrder", response_model_exclude_unset=True
)
async def book(
    order_id: uuid.UUID, body: OrderBooking, actor: Booker, db: Db
) -> CustomerOrderDetails:
    return _shown(await service.book(db, order_id, body.line_id), actor)


@router.post(
    "/{order_id}/bookings",
    operation_id="bookLotForCustomerOrder",
    status_code=201,
    response_model_exclude_unset=True,
)
async def book_lot(
    order_id: uuid.UUID, body: LotForLine, actor: Booker, sent: Sent, db: Db
) -> CustomerOrderDetails:
    """Goods of a chosen lot for one line."""
    view = await service.book_lot(db, sent, order_id, body.line_id, body.lot_id, body.quantity)
    return _shown(view, actor)


@router.post(
    "/{order_id}/release", operation_id="releaseCustomerOrder", response_model_exclude_unset=True
)
async def release(
    order_id: uuid.UUID, body: OrderRelease, actor: Booker, db: Db
) -> CustomerOrderDetails:
    """Its goods are free then, and it waits for nothing."""
    return _shown(await service.release(db, order_id, body.line_id, body.booking_id), actor)


@router.post(
    "/{order_id}/cancel", operation_id="cancelCustomerOrder", response_model_exclude_unset=True
)
async def cancel(
    order_id: uuid.UUID, actor: Remover, version: BasedOn, db: Db
) -> CustomerOrderDetails:
    """A confirmed one, for good."""
    return _shown(await service.cancel(db, order_id, version), actor)


@router.delete("/{order_id}", operation_id="deleteCustomerOrder", status_code=204)
async def delete_order(order_id: uuid.UUID, actor: Remover, version: BasedOn, db: Db) -> None:
    await service.delete(db, order_id, version)


@router.post(
    "/{order_id}/restore", operation_id="restoreCustomerOrder", response_model_exclude_unset=True
)
async def restore_order(
    order_id: uuid.UUID, actor: Remover, version: BasedOn, db: Db
) -> CustomerOrderDetails:
    return _shown(await service.restore(db, order_id, version), actor)
