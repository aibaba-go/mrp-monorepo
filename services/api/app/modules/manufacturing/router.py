"""Endpoints for manufacturing orders (FR-MFG). Who may not see costs gets the orders without them,
as all these endpoints have `response_model_exclude_unset`. Using parts and finishing need the
rights for the stock (FR-MFG-19)."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, Field

from app.core.access import Access, database, requires
from app.core.errors import AppError
from app.core.fields import DECIMAL_TEXT, LEFT_OUT, Code, Notes, Positive
from app.core.lists import Listing, Page
from app.core.once import Submission, submission
from app.core.versions import based_on
from app.modules.manufacturing import orders as service
from app.modules.manufacturing import planning

router = APIRouter(prefix="/api/v1/manufacturing-orders", tags=["manufacturing"])
Db = Annotated[Any, Depends(database)]
BasedOn = Annotated[int, Depends(based_on)]
Sent = Annotated[Submission, Depends(submission)]
Reader = Annotated[Access, Depends(requires("manufacturing_orders", "read"))]
Creator = Annotated[Access, Depends(requires("manufacturing_orders", "create"))]
Editor = Annotated[Access, Depends(requires("manufacturing_orders", "update"))]
Remover = Annotated[Access, Depends(requires("manufacturing_orders", "delete"))]


def _with_stock(permission: str) -> Any:
    async def check(actor: Reader) -> Access:
        if permission not in actor.permissions:
            raise AppError(403, "forbidden", "error.forbidden")
        return actor

    return check


Worker = Annotated[Access, Depends(_with_stock("stock:create"))]
Undoer = Annotated[Access, Depends(_with_stock("stock:delete"))]

Amount = Annotated[Decimal, *DECIMAL_TEXT]
Status = Literal["new", "in_progress", "done", "canceled"]
PartsState = Literal["missing", "delayed", "expected", "ready", "owed"]
Responses: Any = {"response_model_exclude_unset": True}


# ---- what is sent


class OrderToPlan(BaseModel):
    item_id: uuid.UUID
    quantity: Positive
    bom_id: uuid.UUID | None = Field(default=None, description="Else the first of the product")
    with_parts: bool = Field(
        default=False, description="Also orders for the parts that are missing and can be made"
    )


class NewManufacturingOrder(OrderToPlan):
    due_on: date
    starts_on: date | None = None
    manager_id: uuid.UUID | None = None
    notes: Notes | None = None


class PartToSave(BaseModel):
    id: uuid.UUID | None = None
    item_id: uuid.UUID
    quantity: Positive


class ManufacturingOrderChange(BaseModel):
    code: Code = LEFT_OUT
    quantity: Positive = LEFT_OUT
    due_on: date = LEFT_OUT
    starts_on: date | None = None
    manager_id: uuid.UUID | None = None
    notes: Notes | None = None
    parts: list[PartToSave] = Field(default=LEFT_OUT, max_length=service.MOST_PARTS)


class PartChoice(BaseModel):
    part_id: uuid.UUID | None = Field(default=None, description="Left out: all parts")


class LotChoice(BaseModel):
    part_id: uuid.UUID
    lot_id: uuid.UUID
    quantity: Positive


class Finish(BaseModel):
    quantity: Positive = Field(description="What was really made")
    location_id: uuid.UUID
    finished_on: date | None = Field(default=None, description="Left out: now")


# ---- what is shown


class PlannedPart(BaseModel):
    item_id: uuid.UUID
    item_code: str
    item_name: str
    unit_name: str
    is_stocked: bool
    quantity: Amount
    free: Amount
    missing: Amount
    can_be_made: bool
    unit_cost: Amount | None = Field(default=None, description="Only for those who see costs")


class PlannedOrder(BaseModel):
    """One of the orders that will be made; the first is the one that was asked for."""

    item_id: uuid.UUID
    item_code: str
    item_name: str
    quantity: Amount
    bom_id: uuid.UUID | None
    minutes: Amount
    parts: list[PlannedPart]
    cost: Amount | None = Field(default=None, description="Only for those who see costs")
    per_piece: Amount | None = None
    cost_is_complete: bool | None = None


class ManufacturingOrderInList(BaseModel):
    id: uuid.UUID
    code: str
    item_id: uuid.UUID
    item_code: str
    item_name: str
    unit_name: str
    quantity: Amount
    made_quantity: Amount | None
    status: Status
    parts_state: PartsState | None = Field(description="Empty when nobody waits for parts")
    is_overdue: bool
    starts_on: date | None
    due_on: date
    manager_id: uuid.UUID | None
    manager_name: str | None


class PartLot(BaseModel):
    lot_id: uuid.UUID
    lot_code: str
    quantity: Amount
    expected_on: date | None = Field(description="Empty: it is there, or was used")


class ManufacturingPart(BaseModel):
    id: uuid.UUID
    item_id: uuid.UUID
    item_code: str
    item_name: str
    unit_name: str
    is_stocked: bool
    quantity: Amount
    used: Amount
    booked: Amount
    there: Amount = Field(description="Of what is booked")
    missing: Amount
    booked_lots: list[PartLot]
    used_lots: list[PartLot]
    cost: Amount | None = Field(default=None, description="Only for those who see costs")


class ManufacturingOperation(BaseModel):
    id: uuid.UUID
    work_center_name: str
    description: str
    minutes: Amount
    cost: Amount | None = None


class OrderCosts(BaseModel):
    materials: Amount
    operations: Amount
    total: Amount
    per_piece: Amount


class RelatedOrder(BaseModel):
    id: uuid.UUID
    code: str


class ManufacturingOrderDetails(ManufacturingOrderInList):
    notes: str | None
    bom_id: uuid.UUID | None
    bom_code: str | None
    bom_revision: int | None
    lot_id: uuid.UUID
    lot_code: str
    started_at: AwareDatetime | None
    finished_at: AwareDatetime | None
    parts: list[ManufacturingPart]
    operations: list[ManufacturingOperation]
    parent: RelatedOrder | None = Field(description="The order that it was planned for")
    children: list[RelatedOrder]
    costs: OrderCosts | None = Field(default=None, description="Only for those who see costs")
    version: int


class ProductionManager(BaseModel):
    id: uuid.UUID
    name: str | None
    active: bool


def _sees_costs(actor: Access) -> bool:
    return "costs:read" in actor.permissions


def _planned(one: planning.Plan, actor: Access) -> PlannedOrder:
    costs = _sees_costs(actor)

    def part(p: planning.PlannedPart) -> PlannedPart:
        seen: dict[str, Any] = {"unit_cost": p.unit_cost} if costs else {}
        return PlannedPart(
            item_id=p.item.id,
            item_code=p.item.code,
            item_name=p.item.name,
            unit_name=p.unit_name,
            is_stocked=p.item.is_stocked,
            quantity=p.quantity,
            free=p.free,
            missing=p.missing,
            can_be_made=p.item.source == "made",
            **seen,
        )

    seen: dict[str, Any] = {}
    if costs:
        seen = {"cost": one.cost, "per_piece": one.per_piece, "cost_is_complete": one.is_complete}
    return PlannedOrder(
        item_id=one.item.id,
        item_code=one.item.code,
        item_name=one.item.name,
        quantity=one.quantity,
        bom_id=one.bom_id,
        minutes=one.minutes,
        parts=[part(p) for p in one.parts],
        **seen,
    )


def _head(one: service.OrderView | service.ListedOrder) -> dict[str, Any]:
    order = one.order
    names = ("id", "code", "quantity", "made_quantity", "status", "starts_on", "due_on")
    return {name: getattr(order, name) for name in (*names, "manager_id")} | {
        "item_id": one.item.id,
        "item_code": one.item.code,
        "item_name": one.item.name,
        "unit_name": one.unit_name,
        "parts_state": one.parts_state,
        "is_overdue": one.is_overdue,
        "manager_name": one.manager_name,
    }


def _part(view: service.OrderView, one: service.PartView, *, costs: bool) -> ManufacturingPart:
    seen: dict[str, Any] = {"cost": service.exact.rounded(one.cost, 2)} if costs else {}
    return ManufacturingPart(
        id=one.part.id,
        item_id=one.item.id,
        item_code=one.item.code,
        item_name=one.item.name,
        unit_name=one.unit_name,
        is_stocked=one.item.is_stocked,
        quantity=one.part.quantity,
        used=one.used.quantity,
        booked=one.goods.booked,
        there=one.goods.there,
        missing=one.missing,
        booked_lots=[
            PartLot(
                lot_id=kept.booking.lot_id,  # type: ignore[arg-type]
                lot_code=kept.lot_code,
                quantity=kept.booking.quantity,
                expected_on=kept.expected_on,
            )
            for kept in one.goods.kept
        ],
        used_lots=[
            PartLot(lot_id=use.lot_id, lot_code=code, quantity=use.quantity, expected_on=None)
            for use, code in view.used
            if use.line_id == one.part.id
        ],
        **seen,
    )


def _shown(view: service.OrderView, reader: Access) -> ManufacturingOrderDetails:
    order, costs = view.order, _sees_costs(reader)
    seen: dict[str, Any] = {}
    if costs:
        seen["costs"] = OrderCosts(
            materials=view.cost - view.operation_costs,
            operations=view.operation_costs,
            total=view.cost,
            per_piece=view.per_piece,
        )
    parent = None
    if order.parent_id and view.parent_code:
        parent = RelatedOrder(id=order.parent_id, code=view.parent_code)
    return ManufacturingOrderDetails(
        **_head(view),
        notes=order.notes,
        bom_id=order.bom_id,
        bom_code=view.bom_code,
        bom_revision=order.bom_revision,
        lot_id=order.lot_id,
        lot_code=view.lot_code,
        started_at=order.started_at,
        finished_at=order.finished_at,
        parts=[_part(view, one, costs=costs) for one in view.parts],
        operations=[
            ManufacturingOperation(
                id=one.operation.id,
                work_center_name=one.operation.work_center_name,
                description=one.operation.description,
                minutes=one.minutes,
                **({"cost": one.cost} if costs else {}),
            )
            for one in view.operations
        ],
        parent=parent,
        children=[RelatedOrder(id=one, code=code) for one, code in view.children],
        version=order.version,
        **seen,
    )


# ---- endpoints


@router.get("", operation_id="listManufacturingOrders", **Responses)
async def list_orders(
    reader: Reader,
    db: Db,
    listing: Listing,
    status: Status | None = None,
    manager_id: uuid.UUID | None = None,
    item_id: uuid.UUID | None = None,
) -> Page[ManufacturingOrderInList]:
    """Without a status: all but the canceled ones."""
    wanted = service.OrderFilter(status, manager_id, item_id)
    rows, total, more = await service.list_page(db, listing, wanted)
    return Page(
        items=[ManufacturingOrderInList(**_head(row)) for row in rows],
        page=listing.page,
        page_size=listing.page_size,
        total=total,
        more=more,
    )


@router.post("/plan", operation_id="planManufacturingOrder", **Responses)
async def plan(body: OrderToPlan, actor: Creator, db: Db) -> list[PlannedOrder]:
    """What the order would need and cost; nothing is saved."""
    found = await planning.plan(
        db, body.item_id, body.quantity, body.bom_id, with_parts=body.with_parts
    )
    return [_planned(one, actor) for one in found.all_()]


@router.post("", operation_id="createManufacturingOrder", status_code=201, **Responses)
async def create_order(
    body: NewManufacturingOrder, actor: Creator, sent: Sent, db: Db
) -> ManufacturingOrderDetails:
    sent_values = {name: value for name, value in body if name in body.model_fields_set}
    new = service.New(**{"manager_id": actor.membership_id, **sent_values})
    return _shown(await service.create(db, sent, new), actor)


@router.get("/managers", operation_id="listProductionManagers")
async def list_managers(reader: Reader, db: Db) -> list[ProductionManager]:
    return [
        ProductionManager(id=one.id, name=one.name, active=one.active)
        for one in await service.list_managers(db)
    ]


@router.get("/{order_id}", operation_id="getManufacturingOrder", **Responses)
async def get_order(order_id: uuid.UUID, reader: Reader, db: Db) -> ManufacturingOrderDetails:
    return _shown(await service.get(db, order_id), reader)


@router.patch("/{order_id}", operation_id="updateManufacturingOrder", **Responses)
async def update_order(
    order_id: uuid.UUID, body: ManufacturingOrderChange, actor: Editor, version: BasedOn, db: Db
) -> ManufacturingOrderDetails:
    values = {name: value for name, value in body if name in body.model_fields_set}
    if "parts" in values:
        values["parts"] = [dict(one) for one in body.parts]
    return _shown(await service.update(db, order_id, version, values), actor)


@router.post("/{order_id}/book", operation_id="bookProductionParts", **Responses)
async def book(
    order_id: uuid.UUID, body: PartChoice, actor: Editor, version: BasedOn, db: Db
) -> ManufacturingOrderDetails:
    return _shown(await service.book(db, order_id, version, body.part_id), actor)


@router.post("/{order_id}/book-lot", operation_id="bookProductionLot", **Responses)
async def book_lot(
    order_id: uuid.UUID, body: LotChoice, actor: Editor, version: BasedOn, db: Db
) -> ManufacturingOrderDetails:
    view = await service.book_lot(db, order_id, version, body.part_id, body.lot_id, body.quantity)
    return _shown(view, actor)


@router.post("/{order_id}/release", operation_id="releaseProductionParts", **Responses)
async def release(
    order_id: uuid.UUID, body: PartChoice, actor: Editor, version: BasedOn, db: Db
) -> ManufacturingOrderDetails:
    return _shown(await service.release(db, order_id, version, body.part_id), actor)


@router.post("/{order_id}/start", operation_id="startManufacturingOrder", **Responses)
async def start(
    order_id: uuid.UUID, actor: Editor, version: BasedOn, db: Db
) -> ManufacturingOrderDetails:
    return _shown(await service.start(db, order_id, version), actor)


@router.post("/{order_id}/use", operation_id="useProductionParts", **Responses)
async def use(
    order_id: uuid.UUID, body: PartChoice, actor: Worker, version: BasedOn, db: Db
) -> ManufacturingOrderDetails:
    """Takes booked parts out of the stock before the end."""
    return _shown(await service.consume(db, order_id, version, body.part_id), actor)


@router.post("/{order_id}/finish", operation_id="finishManufacturingOrder", **Responses)
async def finish(
    order_id: uuid.UUID, body: Finish, actor: Worker, version: BasedOn, db: Db
) -> ManufacturingOrderDetails:
    view = await service.finish(
        db, order_id, version, body.quantity, body.location_id, body.finished_on
    )
    return _shown(view, actor)


@router.post("/{order_id}/catch-up", operation_id="useOwedParts", **Responses)
async def catch_up(
    order_id: uuid.UUID, actor: Worker, version: BasedOn, db: Db
) -> ManufacturingOrderDetails:
    """Uses the parts that were missing at the end and have come since."""
    return _shown(await service.catch_up(db, order_id, version), actor)


@router.post("/{order_id}/undo-finish", operation_id="returnToProduction", **Responses)
async def undo_finish(
    order_id: uuid.UUID, actor: Undoer, version: BasedOn, db: Db
) -> ManufacturingOrderDetails:
    return _shown(await service.undo_finish(db, order_id, version), actor)


@router.post("/{order_id}/cancel", operation_id="cancelManufacturingOrder", **Responses)
async def cancel(
    order_id: uuid.UUID, actor: Remover, version: BasedOn, db: Db
) -> ManufacturingOrderDetails:
    return _shown(await service.cancel(db, order_id, version), actor)
