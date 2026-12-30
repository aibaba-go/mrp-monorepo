"""Endpoints for stock (FR-INV). Costs are left out for those who may not see them, as all these
endpoints have `response_model_exclude_unset`."""

import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.core import checks
from app.core.access import Access, database, requires
from app.core.errors import AppError
from app.core.lists import Listing, Page
from app.core.once import Submission, submission
from app.core.versions import based_on
from app.modules.inventory import reports, schemas, service

router = APIRouter(prefix="/api/v1", tags=["inventory"])
Db = Annotated[Any, Depends(database)]
BasedOn = Annotated[int, Depends(based_on)]
Sent = Annotated[Submission, Depends(submission)]
Reader = Annotated[Access, Depends(requires("stock", "read"))]
Creator = Annotated[Access, Depends(requires("stock", "create"))]
Editor = Annotated[Access, Depends(requires("stock", "update"))]
Remover = Annotated[Access, Depends(requires("stock", "delete"))]


# ---- locations


def _location(view: service.LocationView) -> schemas.LocationDetails:
    one = view.location
    return schemas.LocationDetails(
        id=one.id, code=one.code, notes=one.notes, lots=view.lots, version=one.version
    )


@router.get("/locations", operation_id="listLocations")
async def list_locations(reader: Reader, db: Db) -> list[schemas.LocationDetails]:
    return [_location(view) for view in await service.list_locations(db)]


@router.post("/locations", operation_id="createLocation", status_code=201)
async def create_location(
    body: schemas.NewLocation, actor: Creator, sent: Sent, db: Db
) -> schemas.LocationDetails:
    return _location(await service.create_location(db, sent, body.code, body.notes))


@router.patch("/locations/{location_id}", operation_id="updateLocation")
async def update_location(
    location_id: uuid.UUID, body: schemas.LocationChange, actor: Editor, version: BasedOn, db: Db
) -> schemas.LocationDetails:
    values = body.model_dump(exclude_unset=True)
    return _location(await service.update_location(db, location_id, version, values))


@router.delete("/locations/{location_id}", operation_id="deleteLocation", status_code=204)
async def delete_location(location_id: uuid.UUID, actor: Remover, version: BasedOn, db: Db) -> None:
    await service.delete_location(db, location_id, version)


# ---- lots


def _shown[T: schemas.LotSummary](kind: type[T], view: service.LotView, reader: Access) -> T:
    lot = view.lot
    known = {name: getattr(lot, name) for name in kind.model_fields if hasattr(lot, name)}
    known["status"] = lot.state
    if service.may_see_costs(reader):
        known["value"] = lot.remaining_value
    else:
        del known["unit_cost"]
    if kind is schemas.LotDetails:
        known["split_from_code"] = view.split_from
    return kind(
        **known,
        item_code=view.item.code,
        item_name=view.item.name,
        unit_name=view.unit_name,
        location_code=view.location.code,
        booked=view.booked,
        free=view.free,
    )


@router.get("/lots", operation_id="listLots", response_model_exclude_unset=True)
async def list_lots(
    reader: Reader,
    db: Db,
    listing: Listing,
    state: schemas.LotState = "there",
    item_id: uuid.UUID | None = None,
    location_id: uuid.UUID | None = None,
) -> Page[schemas.LotSummary]:
    wanted = service.LotFilter(state, item_id, location_id)
    rows, total, more = await service.list_lots(db, reader, listing, wanted)
    return Page(
        items=[_shown(schemas.LotSummary, view, reader) for view in rows],
        page=listing.page,
        page_size=listing.page_size,
        total=total,
        more=more,
    )


@router.post("/lots", operation_id="createLot", status_code=201, response_model_exclude_unset=True)
async def create_lot(
    body: schemas.NewLot, actor: Creator, sent: Sent, db: Db
) -> schemas.LotDetails:
    # `dict(body)`, as `model_dump` would make text of the numbers
    return _shown(schemas.LotDetails, await service.create_lot(db, actor, sent, dict(body)), actor)


@router.get("/lots/{lot_id}", operation_id="getLot", response_model_exclude_unset=True)
async def get_lot(lot_id: uuid.UUID, reader: Reader, db: Db) -> schemas.LotDetails:
    return _shown(schemas.LotDetails, await service.get_lot(db, lot_id), reader)


@router.get("/lots/{lot_id}/bookings", operation_id="listBookingsOfLot")
async def list_bookings(lot_id: uuid.UUID, reader: Reader, db: Db) -> list[schemas.LotBooking]:
    """For whom its goods are kept, the most urgent first."""
    return [
        schemas.LotBooking(
            id=one.id,
            order_id=one.order_id,
            order_code=code,
            quantity=one.quantity,
            needed_on=one.needed_on,
        )
        for one, code in await service.bookings_of_lot(db, lot_id)
    ]


@router.patch("/lots/{lot_id}", operation_id="updateLot", response_model_exclude_unset=True)
async def update_lot(
    lot_id: uuid.UUID, body: schemas.LotChange, actor: Editor, version: BasedOn, db: Db
) -> schemas.LotDetails:
    values = {name: value for name, value in body if name in body.model_fields_set}
    view = await service.update_lot(db, actor, lot_id, version, values)
    return _shown(schemas.LotDetails, view, actor)


@router.post("/lots/{lot_id}/cancel", operation_id="cancelLot", response_model_exclude_unset=True)
async def cancel_lot(
    lot_id: uuid.UUID, actor: Remover, version: BasedOn, db: Db
) -> schemas.LotDetails:
    return _shown(schemas.LotDetails, await service.cancel_lot(db, lot_id, version), actor)


@router.post(
    "/lots/{lot_id}/move",
    operation_id="moveLot",
    status_code=201,
    response_model_exclude_unset=True,
)
async def move_lot(
    lot_id: uuid.UUID, body: schemas.LotMove, actor: Editor, sent: Sent, db: Db
) -> schemas.LotDetails:
    """The lot that is at the new place then: the same one, or a new one with a part of it."""
    view = await service.move_lot(db, sent, lot_id, body.quantity, body.location_id)
    return _shown(schemas.LotDetails, view, actor)


# ---- write-offs and counting


def _write_off(view: service.WriteOffView, reader: Access) -> schemas.WriteOffDetails:
    one = view.write_off
    names = schemas.WriteOffDetails.model_fields
    known = {name: getattr(one, name) for name in names if hasattr(one, name)}
    if not service.may_see_costs(reader):
        del known["value"]
    return schemas.WriteOffDetails(
        **known,
        lot_code=view.lot.code,
        item_id=view.item.id,
        item_code=view.item.code,
        item_name=view.item.name,
        unit_name=view.unit_name,
    )


@router.get("/write-offs", operation_id="listWriteOffs", response_model_exclude_unset=True)
async def list_write_offs(
    reader: Reader,
    db: Db,
    listing: Listing,
    kind: schemas.WriteOffKind | None = None,
    status: schemas.WriteOffStatus | None = None,
) -> Page[schemas.WriteOffDetails]:
    rows, total, more = await service.list_write_offs(db, listing, kind=kind, status=status)
    return Page(
        items=[_write_off(view, reader) for view in rows],
        page=listing.page,
        page_size=listing.page_size,
        total=total,
        more=more,
    )


@router.post(
    "/write-offs",
    operation_id="createWriteOff",
    status_code=201,
    response_model_exclude_unset=True,
)
async def create_write_off(
    body: schemas.NewWriteOff, actor: Editor, sent: Sent, db: Db
) -> schemas.WriteOffDetails:
    view = await service.create_write_off(
        db, sent, body.lot_id, body.quantity, body.kind, body.note
    )
    return _write_off(view, actor)


@router.post(
    "/write-offs/{write_off_id}/undo",
    operation_id="undoWriteOff",
    response_model_exclude_unset=True,
)
async def undo_write_off(
    write_off_id: uuid.UUID, actor: Remover, db: Db
) -> schemas.WriteOffDetails:
    return _write_off(await service.undo_write_off(db, write_off_id), actor)


@router.post("/stock-counts", operation_id="setCountedQuantity", status_code=201)
async def set_counted_quantity(
    body: schemas.NewCount, actor: Editor, sent: Sent, db: Db
) -> schemas.Counted:
    count = service.Count(**dict(body))
    return schemas.Counted(on_hand=await service.set_counted_quantity(db, actor, sent, count))


# ---- reports

_PROMISES = ("booked", "missing", "available", "expected", "projected")


@router.get("/stock", operation_id="listStock", response_model_exclude_unset=True)
async def list_stock(
    reader: Reader,
    db: Db,
    listing: Listing,
    group_id: uuid.UUID | None = None,
    location_id: uuid.UUID | None = None,
    item_id: uuid.UUID | None = None,
    on: date | None = None,
    also_empty: bool = False,
) -> schemas.StockPage:
    wanted = reports.LevelFilter(group_id, location_id, item_id, on, also_empty)
    levels = await reports.stock_levels(db, reader, listing, wanted)
    costs = service.may_see_costs(reader)

    def row(level: reports.Level) -> schemas.StockLevel:
        seen = {"value": level.value, "average_cost": level.average_cost} if costs else {}
        if reports.is_present(wanted):
            seen |= {name: getattr(level, name) for name in _PROMISES}
        return schemas.StockLevel(
            id=level.item.id,
            code=level.item.code,
            name=level.item.name,
            group_name=level.group_name,
            unit_name=level.unit_name,
            on_hand=level.on_hand,
            **seen,
        )

    return schemas.StockPage(
        items=[row(level) for level in levels.rows],
        page=listing.page,
        page_size=listing.page_size,
        total=levels.total,
        more=levels.more,
        **({"value": levels.value} if costs else {}),
    )


@router.get("/stock-moves", operation_id="listStockMoves", response_model_exclude_unset=True)
async def list_moves(
    reader: Reader,
    db: Db,
    listing: Listing,
    item_id: uuid.UUID | None = None,
    lot_id: uuid.UUID | None = None,
    location_id: uuid.UUID | None = None,
    reason: schemas.MoveReason | None = None,
    since: date | None = None,
    until: date | None = None,
) -> Page[schemas.StockMoveDetails]:
    wanted = reports.MoveFilter(item_id, lot_id, location_id, reason, since, until)
    rows, total, more = await reports.list_moves(db, listing, wanted)
    costs = service.may_see_costs(reader)
    names = schemas.StockMoveDetails.model_fields

    def row(view: reports.MoveView) -> schemas.StockMoveDetails:
        move = view.move
        known = {name: getattr(move, name) for name in names if hasattr(move, name)}
        if not costs:
            del known["value"]
        return schemas.StockMoveDetails(
            **known,
            lot_code=view.lot_code,
            item_code=view.item.code,
            item_name=view.item.name,
            unit_name=view.unit_name,
            location_code=view.location_code,
            document_code=view.document_code,
            balance=view.balance,
        )

    return Page(
        items=[row(view) for view in rows],
        page=listing.page,
        page_size=listing.page_size,
        total=total,
        more=more,
    )


@router.get(
    "/stock-movement",
    operation_id="getStockMovement",
    dependencies=[Depends(requires("costs", "read"))],
)
async def movement(reader: Reader, db: Db, since: date, until: date) -> schemas.Movement:
    found = await reports.movement(db, since, until)
    rows = [
        schemas.MovementRow(reason=one.reason, value_in=one.value_in, value_out=one.value_out)  # type: ignore[arg-type]
        for one in found.rows
    ]
    return schemas.Movement(start=found.start, end=found.end, rows=rows)


@router.get("/stock-check", operation_id="getStockCheck")
async def stock_check(reader: Reader, db: Db) -> schemas.StockCheckResult:
    """What the check of last night has found; only for administrators (FR-INV-23)."""
    if not reader.is_administrator:
        raise AppError(403, "forbidden", "error.forbidden")
    async with db.begin() as session:
        latest = await checks.latest(session)
    if latest is None:
        return schemas.StockCheckResult(checked_at=None, found=0, differences=[])
    return schemas.StockCheckResult.model_validate(latest, from_attributes=True)
