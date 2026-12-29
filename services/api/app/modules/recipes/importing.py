"""BOMs from a table, with one row for each part (FR-COM-25)."""

from collections.abc import Sequence

from sqlalchemy import select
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
from app.modules.items import service as items
from app.modules.items.service import Item
from app.modules.recipes import boms, repository, schemas
from app.modules.recipes.models import Bom


async def _group(db: AsyncSession, rows: Sequence[Cells]) -> list[str]:
    """Rows with the same number are one BOM, and so are those without one for the same product,
    whether they name it or give its number."""
    without = {cells.get("product", "") for cells in rows if not cells.get("code")}
    products = {
        said: found[0].id if len(found) == 1 else said.lower()
        for said, found in (await items.items_by_text(db, without)).items()
    }
    first = await repository.first_boms(
        db, [i for i in products.values() if not isinstance(i, str)]
    )

    def key(cells: Cells) -> str:
        if cells.get("code"):
            return f"code {cells['code']}"
        product = products[cells.get("product", "")]
        known = None if isinstance(product, str) else first.get(product)
        return f"code {known.code}" if known else f"product {product}"

    return [key(cells) for cells in rows]


def _said_once(rows: Sequence[Row], column: str) -> Row | None:
    """The first row that says it. Rows may leave it out, but not contradict each other."""
    saying = [row for row in rows if row.cells.get(column)]
    for row in saying:
        if row.cells[column] != saying[0].cells[column]:
            details = {"value": saying[0].cells[column]}
            raise Refused([(row.line, Problem(column, "error.contradiction", details))])
    return saying[0] if saying else None


async def _parts(on: Importing, rows: Sequence[Row]) -> list[schemas.LineIn]:
    """Reports what is wrong with all of them, not only with the first."""
    lines: list[schemas.LineIn] = []
    problems: list[tuple[int, Problem]] = []
    async with on.database.begin() as db:
        for row in rows:
            try:
                if not row.cells.get("part"):
                    raise Refused([(row.line, Problem("part", "error.cell_required"))])
                part = one_of(row, "part", await items.items_called(db, row.cells["part"]))
                unit = row.cells.get("unit", "")
                units = await items.names_of_units(db, [part.unit_id])
                same = [one for one in units[part.unit_id] if one.lower() == unit.lower()]
                if unit and not same:
                    details = {"value": unit}
                    raise Refused([(row.line, Problem("unit", "error.unknown_unit", details))])
                values = typed(
                    schemas.LineIn,
                    row,
                    numbers=("quantity",),
                    skip=("code", "product", "part", "bom_name", "unit"),
                    known={"item_id": part.id, "sub_unit": same[0] if same else None},
                )
                lines.append(schemas.LineIn(**values))
            except Refused as error:
                problems += error.problems
    if problems:
        raise Refused(problems)
    return lines


async def _product_row(on: Importing, rows: Sequence[Row]) -> Row | None:
    """The first row that says for what the BOM is; no other may say something else."""
    saying = [row for row in rows if row.cells.get("product")]
    async with on.database.begin() as db:
        found = await items.items_by_text(db, {row.cells["product"] for row in saying})
    for row in saying:
        first, this = saying[0].cells["product"], row.cells["product"]
        if [one.id for one in found[this]] != [one.id for one in found[first]]:
            raise Refused([(row.line, Problem("product", "error.contradiction", {"value": first}))])
    return saying[0] if saying else None


async def _product(on: Importing, rows: Sequence[Row]) -> tuple[Bom | None, Item | None]:
    """(the BOM that is there already, the product)"""
    product = await _product_row(on, rows)
    # one of them may give the number, and the others the product
    code = next((row.cells["code"] for row in rows if row.cells.get("code")), None)
    async with on.database.begin() as db:
        item = None
        if product:
            found = await items.items_called(db, product.cells["product"])
            item = one_of(product, "product", found)
        if code:
            known = (await db.execute(select(Bom).where(Bom.code == code))).scalar_one_or_none()
            if known is not None and known.deleted_at is not None:
                raise Refused([(rows[0].line, Problem("code", "error.record_deleted"))])
            if known is not None and item is not None and known.item_id != item.id:
                assert product is not None
                raise Refused([(product.line, Problem("product", "error.other_product"))])
            return known, item
        if item is None:
            raise Refused([(rows[0].line, Problem("product", "error.cell_required"))])
        if on.planned == "created":  # never what somebody, or this file, has made since the check
            return None, item
        first = await repository.first_boms(db, [item.id])
        return first.get(item.id), item


async def save(on: Importing, rows: Sequence[Row]) -> Outcome:
    first = rows[0].line
    if len(rows) > schemas.MOST_LINES:
        details = {"most": schemas.MOST_LINES}
        raise Refused([(first, Problem("part", "error.too_many", details))])
    known, item = await _product(on, rows)
    lines = [values_of(line) for line in await _parts(on, rows)]
    named = _said_once(rows, "bom_name")
    name = named.cells["bom_name"] if named else None
    try:
        if known is not None:
            values = {"lines": lines}
            if name is not None:
                body = Row(first, {"name": name})
                values |= typed(schemas.BomChange, body)
            before = known.version
            view = await boms.update(on.database, known.id, before, values)
            done = "unchanged" if view.bom.version == before else "changed"
        else:
            if item is None:
                raise Refused([(first, Problem("product", "error.cell_required"))])
            code = next((row.cells["code"] for row in rows if row.cells.get("code")), "")
            head = {"code": code, "name": name or ""}
            head = {key: cell for key, cell in head.items() if cell != NOTHING}
            values = typed(
                schemas.NewBom, Row(first, head), known={"item_id": item.id, "lines": lines}
            )
            full = values_of(schemas.NewBom(**values))
            view = await boms.create(on.database, on.submission(), full)
            done = "created"
    except AppError as error:
        raise refusal(error, first, {"item_id": "product", "lines": "part"}) from None
    shown = view.bom.name or view.item.name
    changes = Problem("product", "error.bom_replaced", {"record": f"{view.bom.code} {shown}"})
    # without a number nobody has said which BOM is meant
    said = done != "changed" or any(row.cells.get("code") for row in rows)
    return Outcome(done, view.bom.code, shown, [] if said else [(first, changes)])


BOMS = ImportKind(
    name="boms",
    resource="boms",
    columns=(
        Column("code", ("BOM number", "Number", "BOM")),
        Column("product", ("Product", "Product number", "Product name", "สินค้า"), True),
        Column("part", ("Part", "Part No.", "Part number", "Item", "ชิ้นส่วน"), True),
        Column("quantity", ("Quantity", "Qty", "จำนวน"), True),
        Column("unit", ("Unit", "UoM", "Unit of measurement", "หน่วย")),
        Column("notes", ("Notes", "Remarks", "หมายเหตุ")),
        Column("bom_name", ("BOM name",)),
    ),
    save=save,
    group=_group,
    identifies=None,
)
