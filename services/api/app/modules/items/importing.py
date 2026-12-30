"""Items from a table (FR-COM-15)."""

import uuid
from collections.abc import Sequence

from sqlalchemy import func

from app.core.errors import AppError
from app.core.importing import (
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
from app.modules.items import repository, schemas, service
from app.modules.items.models import Item

_NUMBERS = ("selling_price", "reorder_point", "min_production_quantity")
_SWITCHES = ("is_stocked", "is_sellable", "separate_order")
_CHOICES = {
    "source": {"made": "made", "make": "made", "produced": "made", "manufactured": "made"}
    | {"purchased": "purchased", "bought": "purchased", "buy": "purchased"}
    | {"procured": "purchased", "ผลิต": "made", "ซื้อ": "purchased"},
    "state": {"draft": "draft", "active": "active", "ฉบับร่าง": "draft"},
}
_COLUMNS = {"group_id": "group", "unit_id": "unit"}


async def _references(on: Importing, row: Row) -> dict[str, uuid.UUID]:
    """The group and the unit; what is missing is made if somebody wants that."""
    found: dict[str, uuid.UUID] = {}
    group, unit = row.cells.get("group"), row.cells.get("unit")
    if group:
        async with on.database.begin() as db:
            groups = await repository.list_groups(db)
        same = [one for one in groups if one.code == group]
        same = same or [one for one in groups if one.name.lower() == group.lower()]
        if not same and on.create_missing:
            name = typed(schemas.NewGroup, Row(row.line, {"name": group}))["name"]
            same = [await service.create_group(on.database, on.submission("group"), name, None)]
        found["group_id"] = one_of(row, "group", same).id
    if unit:
        async with on.database.begin() as db:
            units = [one for one, _ in await repository.list_units(db)]
        same_unit = [one for one in units if one.name.lower() == unit.lower()]
        if not same_unit and on.create_missing:
            name = typed(schemas.NewUnit, Row(row.line, {"name": unit}))["name"]
            made = await service.create_unit(on.database, on.submission("unit"), name, [])
            same_unit = [made.unit]
        found["unit_id"] = one_of(row, "unit", same_unit).id
    return found


async def save(on: Importing, rows: Sequence[Row]) -> Outcome:
    [row] = rows
    code, name = row.cells.get("code"), row.cells.get("name")
    warnings: list[tuple[int, Problem]] = []
    async with on.database.begin() as db:
        known = await repository.items_where(db, Item.code == code, limit=1) if code else []
        if on.planned == "created":
            known = []  # made since by somebody: refused, not replaced; made by this row: the same
        if not known and name:
            same = func.lower(Item.name) == name.lower()
            for one in await repository.items_where(db, same, Item.deleted_at.is_(None), limit=1):
                details = {"record": f"{one.code} {one.name}"}
                warnings.append((row.line, Problem("name", "error.same_name", details)))
    if known and known[0].deleted_at is not None:
        raise Refused([(row.line, Problem("code", "error.record_deleted"))])
    try:
        values = typed(
            schemas.ItemChange if known else schemas.NewItem,
            row,
            numbers=_NUMBERS,
            switches=_SWITCHES,
            choices=_CHOICES,
            skip=("group", "unit"),
            known=await _references(on, row),
        )
        if known:
            before = known[0].version
            view = await service.update_item(on.database, on.actor, known[0].id, before, values)
            done = "unchanged" if view.item.version == before else "changed"
        else:
            full = values_of(schemas.NewItem(**values))
            if "selling_price" not in values:
                del full["selling_price"]
            view = await service.create_item(on.database, on.actor, on.submission(), full)
            done = "created"
    except AppError as error:
        raise refusal(error, row.line, _COLUMNS) from None
    except Refused as error:
        raise Refused([(line, _named(problem)) for line, problem in error.problems]) from None
    return Outcome(done, view.item.code, view.item.name, warnings)


def _named(problem: Problem) -> Problem:
    column = _COLUMNS.get(problem.column or "", problem.column)
    return Problem(column, problem.message_key, problem.details)


ITEMS = ImportKind(
    name="items",
    resource="items",
    columns=(
        Column("code", ("Number", "Code", "Part No.", "Part number", "Item number", "รหัส")),
        Column("name", ("Name", "Part description", "Description", "ชื่อ", "รายการ"), True),
        Column("group", ("Group", "Product group", "Group name", "กลุ่ม"), True),
        Column("unit", ("Unit", "UoM", "Unit of measurement", "หน่วย"), True),
        Column("source", ("Source", "Made or purchased")),
        Column("state", ("State",)),
        Column("is_stocked", ("Stocked", "Stock item")),
        Column("is_sellable", ("For sale", "Sellable")),
        Column("selling_price", ("Selling price", "Price", "ราคาขาย")),
        Column("reorder_point", ("Reorder point",)),
        Column("min_production_quantity", ("Smallest production quantity",)),
        Column("separate_order", ("Separate order",)),
        Column("barcode", ("Barcode", "EAN", "บาร์โค้ด")),
        Column("notes", ("Notes", "Free text", "Remarks", "หมายเหตุ")),
    ),
    save=save,
)
