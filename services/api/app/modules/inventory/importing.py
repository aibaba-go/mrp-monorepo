"""Opening stock from a table: each row is a lot (FR-INV-19)."""

from collections.abc import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.importing import (
    NOTHING,
    Cells,
    Column,
    Importing,
    ImportKind,
    Outcome,
    Problem,
    Refused,
    Row,
    one_of,
    refusal,
    typed,
    values_of,
)
from app.modules.inventory import schemas, service
from app.modules.inventory.models import Location
from app.modules.items import service as items

_COLUMNS = {"item_id": "item", "location_id": "location"}
_NUMBERS = ("quantity", "unit_cost")


def _blank(row: Row, column: str) -> bool:
    return row.cells.get(column, "") in ("", NOTHING)


async def _location(on: Importing, row: Row) -> Location:
    if _blank(row, "location"):
        there = await service.list_locations(on.database)
        if len(there) != 1:
            raise Refused([(row.line, Problem("location", "error.cell_required"))])
        return there[0].location
    text = row.cells["location"]
    async with on.database.begin() as db:
        found = await service.locations_called(db, text)
    if not found and on.create_missing:
        code = typed(schemas.NewLocation, Row(row.line, {"code": text}))["code"]
        made = await service.create_location(on.database, on.submission("location"), code, None)
        return made.location
    return one_of(row, "location", found)


async def save(on: Importing, rows: Sequence[Row]) -> Outcome:
    [row] = rows
    missing = [name for name in ("item", "quantity") if _blank(row, name)]
    if missing:
        raise Refused([(row.line, Problem(name, "error.cell_required")) for name in missing])
    async with on.database.begin() as db:
        item = one_of(row, "item", await items.items_called(db, row.cells["item"]))
        code = row.cells.get("code")
        known = await service.lot_called(db, code) if code else None
        entered = await service.lot_as_entered(db, known) if known else None
    try:
        there = known is not None and on.planned != "created"
        # A lot that is there needs no place: it may have been moved since.
        place = known.location_id if known and there else (await _location(on, row)).id
        found = {"item_id": item.id, "location_id": place}
        body = typed(schemas.NewLot, row, numbers=_NUMBERS, skip=("item", "location"), known=found)
        if known and there:
            # What is there now may be less, or elsewhere: goods are not imported twice.
            if known.item_id == item.id and entered == body["quantity"]:
                return Outcome("unchanged", known.code, item.name)
            raise Refused([(row.line, Problem("code", "error.number_taken"))])
        values = values_of(schemas.NewLot(**body))
        view = await service.create_lot(on.database, on.actor, on.submission(), values)
        return Outcome("created", view.lot.code, item.name)
    except AppError as error:
        raise refusal(error, row.line, _COLUMNS) from None


async def _same_lots(_: AsyncSession, table: Sequence[Cells]) -> list[str]:
    return [cells.get("code", "") for cells in table]


STOCK = ImportKind(
    name="stock",
    resource="stock",
    columns=(
        Column("code", ("Lot", "Lot number", "Number")),
        Column("item", ("Item", "Item number", "Part No.", "Part number", "รหัส"), True),
        Column("quantity", ("Quantity", "On hand", "จำนวน"), True),
        Column("location", ("Location", "Storage location", "Place")),
        Column("unit_cost", ("Unit cost", "Cost", "ต้นทุน")),
        Column("received_on", ("Received on", "Received", "Date")),
        Column("notes", ("Notes", "Free text", "Remarks", "หมายเหตุ")),
    ),
    save=save,
    identifies=None,  # every row brings goods, so what they are is always needed
    same=_same_lots,
)
