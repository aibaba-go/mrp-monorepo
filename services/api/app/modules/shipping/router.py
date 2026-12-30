"""Endpoints for shipments (FR-SHP). They tell no prices, so nobody needs a right for those. Sending
and undoing change the stock, which needs its own rights (FR-SHP-13)."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import AwareDatetime, BaseModel, Field

from app.core.access import Access, database, requires
from app.core.errors import AppError
from app.core.fields import DECIMAL_TEXT, LEFT_OUT, Code, Line100, Notes, Positive
from app.core.files import PDF, pdf_answer
from app.core.lists import Listing, Page
from app.core.once import Submission, submission
from app.core.versions import based_on
from app.modules.shipping import shipments as service

router = APIRouter(prefix="/api/v1/shipments", tags=["shipping"])
Db = Annotated[Any, Depends(database)]
BasedOn = Annotated[int, Depends(based_on)]
Sent = Annotated[Submission, Depends(submission)]
Reader = Annotated[Access, Depends(requires("shipments", "read"))]
Creator = Annotated[Access, Depends(requires("shipments", "create"))]
Editor = Annotated[Access, Depends(requires("shipments", "update"))]
Remover = Annotated[Access, Depends(requires("shipments", "delete"))]


def _with_stock(permission: str) -> Any:
    async def check(actor: Editor) -> Access:
        if permission not in actor.permissions:
            raise AppError(403, "forbidden", "error.forbidden")
        return actor

    return check


Sender = Annotated[Access, Depends(_with_stock("stock:update"))]
Undoer = Annotated[Access, Depends(_with_stock("stock:delete"))]

Amount = Annotated[Decimal, *DECIMAL_TEXT]
Status = Literal["new", "shipped", "delivered", "canceled"]


class LineToShip(BaseModel):
    order_line_id: uuid.UUID
    lot_id: uuid.UUID | None = Field(
        default=None, description="Empty for what is not kept in stock"
    )
    quantity: Positive


class NewShipment(BaseModel):
    order_id: uuid.UUID
    ship_on: date | None = None
    lines: list[LineToShip] = Field(min_length=1, max_length=service.MOST_LINES)


class ShipmentChange(BaseModel):
    code: Code = LEFT_OUT
    ship_on: date | None = None
    address: Notes | None = None
    tracking_no: Line100 | None = Field(default=None, description="Also after it has left")
    notes: Notes | None = Field(default=None, description="Also after it has left")
    lines: list[LineToShip] = Field(default=LEFT_OUT, min_length=1, max_length=service.MOST_LINES)


class Sending(BaseModel):
    shipped_on: date | None = Field(default=None, description="Left out: now")


class Delivery(BaseModel):
    delivered_on: date | None = Field(description="Empty: it was not delivered after all")
    received_by: Line100 | None = None
    note: Notes | None = None


class ShippableLine(BaseModel):
    order_line_id: uuid.UUID
    description: str
    item_id: uuid.UUID | None
    item_code: str | None
    unit_name: str
    lot_id: uuid.UUID | None
    lot_code: str | None
    location_code: str | None
    is_there: bool = Field(description="False: the goods are still coming")
    quantity: Amount = Field(description="At most so many")


class ShippableOrder(BaseModel):
    order_id: uuid.UUID
    order_code: str
    customer_name: str
    deliver_on: date | None
    shipping_address: str | None
    lines: list[ShippableLine]


class ReadyOrder(BaseModel):
    order_id: uuid.UUID
    order_code: str
    customer_name: str
    customer_reference: str | None
    deliver_on: date | None
    is_complete: bool = Field(description="Everything that is still to be shipped is there")


class ShipmentInList(BaseModel):
    id: uuid.UUID
    code: str
    order_id: uuid.UUID
    order_code: str
    customer_name: str
    status: Status
    ship_on: date | None
    shipped_at: AwareDatetime | None
    delivered_on: date | None
    tracking_no: str | None


class ShipmentLine(BaseModel):
    id: uuid.UUID
    order_line_id: uuid.UUID | None
    description: str
    item_id: uuid.UUID | None
    item_code: str | None
    unit_name: str
    lot_id: uuid.UUID | None
    lot_code: str | None
    location_code: str | None
    is_there: bool
    quantity: Amount


class ShipmentDetails(ShipmentInList):
    customer_id: uuid.UUID
    customer_code: str
    address: str | None
    notes: str | None
    received_by: str | None
    delivery_note: str | None
    lines: list[ShipmentLine] = Field(description="By the place where they are")
    version: int


def _head(row: Any) -> dict[str, Any]:
    shipment, order, customer = row
    delivered = shipment.delivered_on is not None
    names = ("id", "code", "order_id", "ship_on", "shipped_at", "delivered_on", "tracking_no")
    return {name: getattr(shipment, name) for name in names} | {
        "order_code": order.code,
        "customer_name": customer.name,
        "status": "delivered" if delivered else shipment.status,
    }


def _shown(view: service.ShipmentView) -> ShipmentDetails:
    shipment = view.shipment
    return ShipmentDetails(
        **_head((shipment, view.order, view.customer)),
        customer_id=view.customer.id,
        customer_code=view.customer.code,
        address=shipment.address,
        notes=shipment.notes,
        received_by=shipment.received_by,
        delivery_note=shipment.delivery_note,
        lines=[
            ShipmentLine(
                id=one.line.id,
                order_line_id=one.line.order_line_id,
                description=one.line.description,
                item_id=one.line.item_id,
                item_code=one.item.code if one.item else None,
                unit_name=one.unit_name,
                lot_id=one.line.lot_id,
                lot_code=one.lot.code if one.lot else None,
                location_code=one.lot.location_code if one.lot else None,
                is_there=one.lot is None or one.lot.is_there,
                quantity=one.line.quantity,
            )
            for one in view.lines
        ],
        version=shipment.version,
    )


@router.get("", operation_id="listShipments")
async def list_shipments(
    reader: Reader,
    db: Db,
    listing: Listing,
    status: Status | None = None,
    order_id: uuid.UUID | None = None,
) -> Page[ShipmentInList]:
    """Without a status: all but the canceled ones."""
    wanted = service.ShipmentFilter(status, order_id)
    rows, total, more = await service.list_page(db, listing, wanted)
    return Page(
        items=[ShipmentInList(**_head(row)) for row in rows],
        page=listing.page,
        page_size=listing.page_size,
        total=total,
        more=more,
    )


@router.get("/ready", operation_id="listReadyOrders")
async def list_ready(reader: Reader, db: Db) -> list[ReadyOrder]:
    """Orders with goods in stock that no shipment has yet, the most urgent first."""
    return [
        ReadyOrder(
            order_id=one.order.id,
            order_code=one.order.code,
            customer_name=one.customer.name,
            customer_reference=one.order.customer_reference,
            deliver_on=one.order.deliver_on,
            is_complete=one.order.goods_ready,
        )
        for one in await service.ready(db)
    ]


@router.get("/shippable", operation_id="getShippable")
async def get_shippable(
    reader: Reader, db: Db, order_id: uuid.UUID, shipment_id: uuid.UUID | None = None
) -> ShippableOrder:
    """What can leave of an order, besides what other shipments have; `shipment_id`: the one that
    is being changed."""
    view, lines = await service.shippable(db, order_id, shipment_id)
    return ShippableOrder(
        order_id=view.order.id,
        order_code=view.order.code,
        customer_name=view.customer.name,
        deliver_on=view.order.deliver_on,
        shipping_address=view.order.shipping_address,
        lines=[
            ShippableLine(
                order_line_id=one.order_line_id,
                description=one.description,
                item_id=one.item.id if one.item else None,
                item_code=one.item.code if one.item else None,
                unit_name=one.unit_name,
                lot_id=one.lot_id,
                lot_code=one.lot.code if one.lot else None,
                location_code=one.lot.location_code if one.lot else None,
                is_there=one.lot is None or one.lot.is_there,
                quantity=one.quantity,
            )
            for one in lines
        ],
    )


@router.post("", operation_id="createShipment", status_code=201)
async def create(body: NewShipment, actor: Creator, sent: Sent, db: Db) -> ShipmentDetails:
    lines = [dict(line) for line in body.lines]
    return _shown(await service.create(db, sent, body.order_id, lines, body.ship_on))


@router.get("/{shipment_id}", operation_id="getShipment")
async def get_shipment(shipment_id: uuid.UUID, reader: Reader, db: Db) -> ShipmentDetails:
    return _shown(await service.get(db, shipment_id))


@router.get(
    "/{shipment_id}/document",
    operation_id="getShipmentDocument",
    response_class=Response,
    responses=PDF,
)
async def get_document(shipment_id: uuid.UUID, reader: Reader, db: Db) -> Response:
    """The delivery note for the customer, in the language of the order."""
    name, content = await service.document(db, shipment_id)
    return pdf_answer(name, content)


@router.patch("/{shipment_id}", operation_id="updateShipment")
async def update(
    shipment_id: uuid.UUID, body: ShipmentChange, actor: Editor, version: BasedOn, db: Db
) -> ShipmentDetails:
    values = {name: value for name, value in body if name in body.model_fields_set}
    if "lines" in values:
        values["lines"] = [dict(line) for line in body.lines]
    return _shown(await service.update(db, shipment_id, version, values))


@router.post("/{shipment_id}/ship", operation_id="sendShipment")
async def ship(
    shipment_id: uuid.UUID, body: Sending, actor: Sender, version: BasedOn, db: Db
) -> ShipmentDetails:
    """The goods leave the stock."""
    return _shown(await service.ship(db, shipment_id, version, body.shipped_on))


@router.post("/{shipment_id}/undo", operation_id="undoShipment")
async def undo(shipment_id: uuid.UUID, actor: Undoer, version: BasedOn, db: Db) -> ShipmentDetails:
    return _shown(await service.undo(db, shipment_id, version))


@router.post("/{shipment_id}/cancel", operation_id="cancelShipment")
async def cancel(
    shipment_id: uuid.UUID, actor: Remover, version: BasedOn, db: Db
) -> ShipmentDetails:
    return _shown(await service.cancel(db, shipment_id, version))


@router.post("/{shipment_id}/delivery", operation_id="signShipment")
async def sign(
    shipment_id: uuid.UUID, body: Delivery, actor: Editor, version: BasedOn, db: Db
) -> ShipmentDetails:
    """The customer has received it, or has not after all."""
    view = await service.sign(
        db, shipment_id, version, body.delivered_on, body.received_by, body.note
    )
    return _shown(view)
