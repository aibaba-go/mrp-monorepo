"""Endpoints for purchase orders (FR-PUR). Who may not see costs gets the orders without prices, as
all these endpoints have `response_model_exclude_unset`, and cannot change them. Receiving needs
the rights for the stock (FR-PUR-18)."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints

from app.core.access import Access, database, requires
from app.core.errors import AppError
from app.core.fields import (
    DECIMAL_TEXT,
    LEFT_OUT,
    Code,
    Currency,
    Factor,
    Line50,
    Line100,
    Notes,
    Positive,
    Quantity,
)
from app.core.lists import Listing, Page
from app.core.once import Submission, submission
from app.core.versions import based_on
from app.domain.sales import Sums
from app.modules.purchasing import orders as service
from app.modules.purchasing.service import may_see_costs

router = APIRouter(prefix="/api/v1/purchase-orders", tags=["purchase-orders"])
Db = Annotated[Any, Depends(database)]
BasedOn = Annotated[int, Depends(based_on)]
Sent = Annotated[Submission, Depends(submission)]
Reader = Annotated[Access, Depends(requires("purchase_orders", "read"))]


def _also(resource: str, action: str, permission: str) -> Any:
    allowed = requires(resource, action)

    async def check(actor: Annotated[Access, Depends(allowed)]) -> Access:
        if permission not in actor.permissions:
            raise AppError(403, "forbidden", "error.forbidden")
        return actor

    return check


CostReader = Annotated[Access, Depends(_also("purchase_orders", "read", "costs:read"))]
Creator = Annotated[Access, Depends(_also("purchase_orders", "create", "costs:read"))]
Editor = Annotated[Access, Depends(_also("purchase_orders", "update", "costs:read"))]
Remover = Annotated[Access, Depends(_also("purchase_orders", "delete", "costs:read"))]
Receiver = Annotated[Access, Depends(_also("purchase_orders", "read", "stock:create"))]
Undoer = Annotated[Access, Depends(_also("purchase_orders", "read", "stock:delete"))]

Status = Literal["new", "ordered", "received", "canceled"]
Percent = Annotated[Decimal, Field(ge=0, le=100, decimal_places=2), *DECIMAL_TEXT]
Rate = Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=6), *DECIMAL_TEXT]
Fees = Annotated[Decimal, Field(ge=0, max_digits=16, decimal_places=2), *DECIMAL_TEXT]
Amount = Annotated[Decimal, *DECIMAL_TEXT]
Description = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=2000, pattern=r"^[^\x00]*$"),
]


# ---- what is sent


class PurchaseLineToCalculate(BaseModel):
    quantity: Positive
    price: Quantity | None = Field(default=None, description="Needed before it is ordered")


class PurchaseOrderLineIn(PurchaseLineToCalculate):
    id: uuid.UUID | None = Field(default=None, description="Of a line that is there already")
    description: Description
    item_id: uuid.UUID | None = None
    unit_id: uuid.UUID | None = Field(
        default=None, description="Needed without an item, which has its own"
    )
    vendor_part_no: Line100 | None = None
    vendor_unit: Line50 | None = Field(default=None, description="Empty: the unit of the item")
    conversion: Factor = Field(default=Decimal(1), description="Units of the item in one of it")
    expected_on: date | None = Field(default=None, description="Empty: that of the order")


PurchaseLines = Annotated[list[PurchaseOrderLineIn], Field(max_length=service.MOST_LINES)]


class NewPurchaseOrder(BaseModel):
    vendor_id: uuid.UUID


class PurchaseOrderChange(BaseModel):
    """Only the fields that change; `lines` are all of them."""

    code: Code = LEFT_OUT
    vendor_reference: Line100 | None = None
    manager_id: uuid.UUID | None = None
    currency: Currency = LEFT_OUT
    exchange_rate: Rate | None = None
    tax_rate: Percent = LEFT_OUT
    discount: Percent = LEFT_OUT
    fees: Fees = LEFT_OUT
    expected_on: date | None = None
    notes: Notes | None = None
    internal_notes: Notes | None = None
    lines: PurchaseLines = LEFT_OUT


class PurchaseOrderToCalculate(BaseModel):
    currency: Currency
    discount: Percent
    tax_rate: Percent
    fees: Fees
    lines: Annotated[list[PurchaseLineToCalculate], Field(max_length=service.MOST_LINES)]


class ArrivedLine(BaseModel):
    line_id: uuid.UUID
    quantity: Positive = Field(description="In the unit of the line; more than ordered is taken")
    location_id: uuid.UUID | None = Field(
        default=None, description="Needed for what is kept in stock"
    )


class Receipt(BaseModel):
    lines: Annotated[list[ArrivedLine], Field(min_length=1, max_length=service.MOST_LINES * 2)]
    received_on: date | None = Field(default=None, description="Empty: now")


# ---- what comes back


class PurchaseTotals(BaseModel):
    lines_total: Amount
    discount: Amount
    net: Amount
    tax: Amount
    fees: Amount
    gross: Amount


class PurchaseOrderLine(BaseModel):
    id: uuid.UUID
    description: str
    item_id: uuid.UUID | None
    item_code: str | None
    item_name: str | None
    item_state: str | None
    is_stocked: bool
    unit_id: uuid.UUID
    unit_name: str
    vendor_part_no: str | None
    vendor_unit: str | None
    conversion: Factor
    quantity: Positive
    pieces: Amount = Field(description="In the unit of the item")
    expected_on: date | None
    lot_id: uuid.UUID | None = Field(description="Of the goods, from ordering on")
    received_at: AwareDatetime | None = Field(description="Empty: still to come")
    price: Quantity | None = Field(default=None, description="Only for those who may see costs")
    amount: Amount | None = None


class PurchaseOrderInList(BaseModel):
    id: uuid.UUID
    code: str
    vendor_id: uuid.UUID
    vendor_name: str
    vendor_reference: str | None
    status: Status
    expected_on: date | None = Field(description="Of the goods that come next")
    is_overdue: bool
    lines: int
    received_lines: int
    currency: Currency
    gross: Amount | None = Field(default=None, description="Only for those who may see costs")
    manager_id: uuid.UUID | None
    manager_name: str | None
    deleted: bool


class PurchaseOrderDetails(BaseModel):
    id: uuid.UUID
    code: str
    vendor_id: uuid.UUID
    vendor_code: str
    vendor_name: str
    vendor_reference: str | None
    status: Status
    is_overdue: bool
    ordered_on: date | None
    manager_id: uuid.UUID | None
    manager_name: str | None
    currency: Currency
    tax_rate: Percent
    discount: Percent
    expected_on: date | None
    notes: str | None
    internal_notes: str | None
    lines: list[PurchaseOrderLine]
    exchange_rate: Rate | None = Field(
        default=None, description="What 1 of its currency is worth in that of the company"
    )
    fees: Amount | None = Field(default=None, description="Freight and others, part of the costs")
    totals: PurchaseTotals | None = None
    deleted: bool
    version: int = Field(description="Send it back as If-Match with a change")


class PurchaseCalculation(BaseModel):
    amounts: list[Amount | None]
    totals: PurchaseTotals | None


class PurchaseManager(BaseModel):
    id: uuid.UUID
    name: str
    active: bool = Field(description="Only these can get more orders")


class PurchaseProposal(BaseModel):
    """What the terms of the vendor say."""

    vendor_part_no: str | None
    vendor_unit: str | None
    conversion: Factor
    quantity: Positive | None = Field(description="Empty: nothing was needed, and no minimum")
    price: Quantity | None = Field(description="Empty: there are no terms")
    expected_on: date


def _any(value: str) -> Any:
    return value


def _totals(sums: Sums | None, fees: Decimal) -> PurchaseTotals | None:
    if sums is None:
        return None
    return PurchaseTotals(**{**vars(sums), "gross": sums.gross + fees}, fees=fees)


def _line(view: service.OrderView, one: service.LineView, *, costs: bool) -> PurchaseOrderLine:
    line, item = one.line, one.item
    seen: dict[str, Any] = {"price": line.price, "amount": view.amount(line)} if costs else {}
    own = {name: getattr(line, name) for name in PurchaseOrderLine.model_fields if name in _OWN}
    return PurchaseOrderLine(
        **own,
        item_code=item.code if item else None,
        item_name=item.name if item else None,
        item_state=item.state if item else None,
        is_stocked=one.is_stocked,
        unit_name=one.unit_name,
        pieces=one.pieces,
        **seen,
    )


_OWN = {
    "id",
    "description",
    "item_id",
    "unit_id",
    "vendor_part_no",
    "vendor_unit",
    "conversion",
    "quantity",
    "expected_on",
    "lot_id",
    "received_at",
}


def _shown(view: service.OrderView, reader: Access) -> PurchaseOrderDetails:
    order, vendor = view.order, view.vendor
    costs = may_see_costs(reader)
    hidden = {"exchange_rate", "fees"}
    own = {
        name: getattr(order, name)
        for name in PurchaseOrderDetails.model_fields
        if hasattr(order, name) and (costs or name not in hidden)
    }
    seen: dict[str, Any] = {"totals": _totals(view.sums, order.fees)} if costs else {}
    return PurchaseOrderDetails(
        **own,
        vendor_code=vendor.code,
        vendor_name=vendor.name,
        manager_name=view.manager_name,
        is_overdue=view.is_overdue,
        lines=[_line(view, one, costs=costs) for one in view.lines],
        deleted=order.deleted_at is not None,
        **seen,
    )


def _row(row: service.ListedOrder, reader: Access) -> PurchaseOrderInList:
    order = row.order
    seen: dict[str, Any] = {"gross": order.gross} if may_see_costs(reader) else {}
    return PurchaseOrderInList(
        id=order.id,
        code=order.code,
        vendor_id=order.vendor_id,
        vendor_name=row.vendor.name,
        vendor_reference=order.vendor_reference,
        status=_any(order.status),
        expected_on=row.next_on,
        is_overdue=row.is_overdue,
        lines=row.lines,
        received_lines=row.received_lines,
        currency=_any(order.currency),
        manager_id=order.manager_id,
        manager_name=row.manager_name,
        deleted=order.deleted_at is not None,
        **seen,
    )


@router.get("", operation_id="listPurchaseOrders", response_model_exclude_unset=True)
async def list_orders(
    reader: Reader,
    db: Db,
    listing: Listing,
    status: Annotated[
        Status | None, Query(description="Left out: all but the canceled ones")
    ] = None,
    manager_id: uuid.UUID | None = None,
    vendor_id: uuid.UUID | None = None,
    deleted: bool = False,
) -> Page[PurchaseOrderInList]:
    wanted = service.OrderFilter(status, manager_id, vendor_id, deleted)
    rows, total, more = await service.list_page(db, listing, wanted)
    return Page(
        items=[_row(row, reader) for row in rows],
        page=listing.page,
        page_size=listing.page_size,
        total=total,
        more=more,
    )


@router.post(
    "", operation_id="createPurchaseOrder", status_code=201, response_model_exclude_unset=True
)
async def create_order(
    body: NewPurchaseOrder, actor: Creator, sent: Sent, db: Db
) -> PurchaseOrderDetails:
    return _shown(await service.create(db, sent, body.vendor_id, actor.membership_id), actor)


@router.get("/managers", operation_id="listPurchaseManagers")
async def list_managers(reader: Reader, db: Db) -> list[PurchaseManager]:
    return [
        PurchaseManager(id=one.id, name=one.name, active=one.active)
        for one in await service.list_managers(db)
    ]


@router.get("/proposal", operation_id="proposePurchase")
async def propose(
    actor: Editor,
    db: Db,
    vendor_id: uuid.UUID,
    item_id: uuid.UUID,
    needed: Annotated[Positive | None, Query(description="In the unit of the item")] = None,
) -> PurchaseProposal:
    found = await service.propose(db, vendor_id, item_id, needed)
    return PurchaseProposal(**vars(found))


@router.post("/calculate", operation_id="calculatePurchaseOrder")
async def calculate(body: PurchaseOrderToCalculate, actor: Editor) -> PurchaseCalculation:
    """What the content of an order comes to, without saving it."""
    amounts, sums, _ = service.calculate(
        currency=body.currency,
        discount=body.discount,
        tax_rate=body.tax_rate,
        fees=body.fees,
        lines=[dict(line) for line in body.lines],
    )
    return PurchaseCalculation(amounts=amounts, totals=_totals(sums, body.fees))


@router.get("/{order_id}", operation_id="getPurchaseOrder", response_model_exclude_unset=True)
async def get_order(order_id: uuid.UUID, reader: Reader, db: Db) -> PurchaseOrderDetails:
    return _shown(await service.get(db, order_id), reader)


@router.get(
    "/{order_id}/document",
    operation_id="getPurchaseOrderDocument",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}, "description": "The PDF"}},
)
async def get_document(
    order_id: uuid.UUID,
    reader: CostReader,
    db: Db,
    language: Annotated[
        Literal["th", "en"] | None, Query(description="Else that of the country of the vendor")
    ] = None,
) -> Response:
    """For the vendor."""
    name, content = await service.document(db, order_id, language)
    headers = {"Content-Disposition": f'inline; filename="{name}"', "Cache-Control": "no-store"}
    return Response(content, media_type="application/pdf", headers=headers)


@router.patch("/{order_id}", operation_id="updatePurchaseOrder", response_model_exclude_unset=True)
async def update_order(
    order_id: uuid.UUID, body: PurchaseOrderChange, actor: Editor, version: BasedOn, db: Db
) -> PurchaseOrderDetails:
    values = {name: value for name, value in body if name in body.model_fields_set}
    if "lines" in values:
        values["lines"] = [dict(line) for line in body.lines]
    return _shown(await service.update(db, order_id, version, values), actor)


@router.post(
    "/{order_id}/order", operation_id="placePurchaseOrder", response_model_exclude_unset=True
)
async def place(
    order_id: uuid.UUID, actor: Editor, version: BasedOn, db: Db
) -> PurchaseOrderDetails:
    """It was sent to the vendor: its goods are expected from now on."""
    return _shown(await service.place(db, order_id, version), actor)


@router.post(
    "/{order_id}/reopen", operation_id="reopenPurchaseOrder", response_model_exclude_unset=True
)
async def reopen(
    order_id: uuid.UUID, actor: Editor, version: BasedOn, db: Db
) -> PurchaseOrderDetails:
    """It was not ordered after all."""
    return _shown(await service.reopen(db, order_id, version), actor)


@router.post(
    "/{order_id}/receive", operation_id="receivePurchaseOrder", response_model_exclude_unset=True
)
async def receive(
    order_id: uuid.UUID, body: Receipt, actor: Receiver, version: BasedOn, db: Db
) -> PurchaseOrderDetails:
    """What has come, of all lines or of some."""
    came = [service.Arrived(one.line_id, one.quantity, one.location_id) for one in body.lines]
    view = await service.receive(db, order_id, version, came, body.received_on)
    return _shown(view, actor)


@router.post(
    "/{order_id}/lines/{line_id}/undo-receipt",
    operation_id="undoPurchaseReceipt",
    response_model_exclude_unset=True,
)
async def undo_receipt(
    order_id: uuid.UUID, line_id: uuid.UUID, actor: Undoer, version: BasedOn, db: Db
) -> PurchaseOrderDetails:
    return _shown(await service.undo_receipt(db, order_id, line_id, version), actor)


@router.post(
    "/{order_id}/lines/{line_id}/close",
    operation_id="closePurchaseOrderLine",
    response_model_exclude_unset=True,
)
async def close_line(
    order_id: uuid.UUID, line_id: uuid.UUID, actor: Editor, version: BasedOn, db: Db
) -> PurchaseOrderDetails:
    """The rest of an order will not come."""
    return _shown(await service.close_line(db, order_id, line_id, version), actor)


@router.post(
    "/{order_id}/cancel", operation_id="cancelPurchaseOrder", response_model_exclude_unset=True
)
async def cancel(
    order_id: uuid.UUID, actor: Remover, version: BasedOn, db: Db
) -> PurchaseOrderDetails:
    """An ordered one, for good."""
    return _shown(await service.cancel(db, order_id, version), actor)


@router.delete("/{order_id}", operation_id="deletePurchaseOrder", status_code=204)
async def delete_order(order_id: uuid.UUID, actor: Remover, version: BasedOn, db: Db) -> None:
    await service.delete(db, order_id, version)


@router.post(
    "/{order_id}/restore", operation_id="restorePurchaseOrder", response_model_exclude_unset=True
)
async def restore_order(
    order_id: uuid.UUID, actor: Remover, version: BasedOn, db: Db
) -> PurchaseOrderDetails:
    return _shown(await service.restore(db, order_id, version), actor)
