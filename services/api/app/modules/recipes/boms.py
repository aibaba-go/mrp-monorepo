"""BOMs: the parts of a product (FR-MFD-08 to 11).

Everything that changes what a BOM contains first calls `repository.lock_structure`, and
`_check_loop` before its end.
"""

import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, wrong
from app.core.fields import plain
from app.core.lists import ListQuery
from app.core.numbers import take_number
from app.core.once import Submission, earlier_result, remember
from app.core.versions import check_version
from app.domain.recipes import part_quantity
from app.modules.items import service as items
from app.modules.items.service import Item, UnitConversion
from app.modules.recipes import common, repository
from app.modules.recipes.common import Database
from app.modules.recipes.models import Bom, BomLine, Routing

MOST_ROWS = 2000  # of a tree


@dataclass(frozen=True)
class LineView:
    line: BomLine
    item: Item
    unit_name: str
    conversion: UnitConversion | None


@dataclass(frozen=True)
class BomView:
    bom: Bom
    item: Item
    lines: Sequence[LineView]
    routings: Sequence[Routing]


async def list_page(
    database: Database,
    query: ListQuery,
    *,
    item_id: uuid.UUID | None = None,
    part_id: uuid.UUID | None = None,
    deleted: bool = False,
) -> tuple[Sequence[tuple[Bom, Item, int]], int, bool]:
    conditions: list[ColumnElement[bool]] = [
        Bom.deleted_at.is_not(None) if deleted else Bom.deleted_at.is_(None)
    ]
    if item_id is not None:
        conditions.append(Bom.item_id == item_id)
    if part_id is not None:
        conditions.append(repository.uses_part(part_id))
    async with database.begin() as db:
        return await repository.list_recipes(db, Bom, conditions, query)


async def get(database: Database, bom_id: uuid.UUID) -> BomView:
    async with database.begin() as db:
        return await _view(db, *await common.find(db, Bom, bom_id))


async def _view(db: AsyncSession, bom: Bom, item: Item) -> BomView:
    lines = [LineView(*row) for row in await repository.lines_of(db, [bom.id])]
    return BomView(bom, item, lines, await repository.routings_of(db, bom.id))


def _content(view: BomView) -> dict[str, Any]:
    """With names: a version keeps showing what it was made of (AC-MFD-24)."""
    return {
        "lines": [
            {
                "item_id": str(line.item.id),
                "item_code": line.item.code,
                "item_name": line.item.name,
                "unit_name": line.unit_name,
                "sub_unit": line.line.sub_unit,
                "quantity": plain(line.line.quantity),
                "notes": line.line.notes,
            }
            for line in view.lines
        ],
        "routings": [
            {"id": str(r.id), "code": r.code, "name": r.name or view.item.name}
            for r in view.routings
        ],
    }


async def _settled(db: AsyncSession, lines: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Checked and as they are stored; nobody deletes the parts until the end."""
    parts = await items.hold_items(db, {line["item_id"] for line in lines})
    if any(line["item_id"] not in parts for line in lines):
        raise wrong("lines")
    if gone := [p for p in parts.values() if p.deleted_at is not None]:
        raise common.uses_deleted([f"{part.code} {part.name}" for part in gone])
    units = await items.names_of_units(db, {part.unit_id for part in parts.values()})
    settled: list[dict[str, Any]] = []
    for line in lines:
        part = parts[line["item_id"]]
        unit_id = part.unit_id
        unit, *others = units[unit_id]
        if line["unit_name"] not in (None, unit):
            details = {"item": f"{part.code} {part.name}", "unit": line["unit_name"]}
            raise AppError(409, "other_unit", "error.other_unit", ["lines"], details)
        sub_unit = line["sub_unit"] if line["sub_unit"] != unit else None
        if sub_unit is not None and sub_unit not in others:
            raise wrong("lines", "unknown_unit")
        stored = {name: line[name] for name in ("item_id", "quantity", "notes")}
        settled.append({**stored, "sub_unit": sub_unit, "unit_id": unit_id})
    return settled


async def _check_loop(db: AsyncSession, product: uuid.UUID) -> None:
    if way := await _way(db, product, {product}):
        raise await _loop(db, way)


async def _loop(db: AsyncSession, way: Sequence[uuid.UUID]) -> AppError:
    known = await items.hold_items(db, set(way))
    names = " → ".join(known[one].name for one in way)
    return AppError(409, "bom_loop", "error.bom_loop", ["lines"], {"path": names})


async def _way(
    db: AsyncSession, start: uuid.UUID, ends: Collection[uuid.UUID]
) -> list[uuid.UUID] | None:
    """From a product down through its parts to one of `ends`. Level by level, and every item
    only once, however often it is used."""
    came_from: dict[uuid.UUID, uuid.UUID] = {}
    level = {start}
    while level:
        below: set[uuid.UUID] = set()
        for owner, part in await repository.parts_of_products(db, level):
            if part in ends:
                way = [owner]
                while way[-1] != start:
                    way.append(came_from[way[-1]])
                return [*reversed(way), part]
            if part not in came_from:
                came_from[part] = owner
                below.add(part)
        level = below
    return None


async def _routings(db: AsyncSession, item: Item, ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    held = await repository.hold_routings(db, item.id, ids)
    if missing := set(ids) - held:
        # an old version may name one that was deleted since
        rows = await repository.lock_recipes(db, Routing, missing)
        gone = [common.label(r, i) for r, i in rows if i.id == item.id]
        raise common.uses_deleted(gone) if gone else wrong("routing_ids")
    return held


async def create(database: Database, sent: Submission, values: dict[str, Any]) -> BomView:
    lines, routing_ids = values.pop("lines"), values.pop("routing_ids")

    async def taken(db: AsyncSession, code: str) -> bool:
        return await repository.has_code(db, Bom, code)

    values["code"] = values["code"] or await take_number(database, "bom", taken)
    try:
        async with database.begin() as db:
            if (earlier := await earlier_result(db, sent)) is not None:
                return await _view(db, *await common.find(db, Bom, earlier))
            await repository.lock_structure(db)
            item = await common.product(db, values["item_id"])
            settled = await _settled(db, lines)
            held = await _routings(db, item, routing_ids)
            bom = Bom(**values, revision=1)
            db.add(bom)
            await db.flush()
            await remember(db, sent, bom.id)
            await repository.replace_lines(db, bom.id, settled)
            await repository.replace_routings(db, bom.id, item.id, held)
            await _check_loop(db, item.id)
            view = await _view(db, bom, item)
            await common.keep_version(db, bom, _content(view))
            await common.record_created(db, bom, item)
            return view
    except IntegrityError as error:
        raise common.refusal(error) from None


def _stored(view: BomView) -> list[dict[str, Any]]:
    names = ("item_id", "unit_id", "sub_unit", "quantity", "notes")
    return [{name: getattr(line.line, name) for name in names} for line in view.lines]


async def update(
    database: Database, bom_id: uuid.UUID, version: int, values: dict[str, Any]
) -> BomView:
    """`values` has only what changes; `lines` and `routing_ids` are all of them."""
    lines, routing_ids = values.pop("lines", None), values.pop("routing_ids", None)
    try:
        async with database.begin() as db:
            if lines is not None:
                await repository.lock_structure(db)
            bom, item = await common.changeable(db, Bom, bom_id, version)
            before = common.head_of(bom)
            for name, value in values.items():
                setattr(bom, name, value)
            view = await _view(db, bom, item)
            other = False
            if lines is not None and (settled := await _settled(db, lines)) != _stored(view):
                await repository.replace_lines(db, bom_id, settled)
                await _check_loop(db, item.id)
                other = True
            if routing_ids is not None and set(routing_ids) != {r.id for r in view.routings}:
                held = await _routings(db, item, routing_ids)
                await repository.replace_routings(db, bom_id, item.id, held)
                other = True
            if other:
                await _next_version(db, bom, item)
                view = await _view(db, bom, item)
            await db.flush()
            await common.record_changed(db, bom, item, before)
            return view
    except IntegrityError as error:
        raise common.refusal(error) from None


async def _next_version(db: AsyncSession, bom: Bom, item: Item) -> None:
    bom.revision += 1
    await db.flush()
    await common.keep_version(db, bom, _content(await _view(db, bom, item)))


async def delete(database: Database, bom_id: uuid.UUID, version: int) -> None:
    async with database.begin() as db:
        await common.delete(db, *await common.changeable(db, Bom, bom_id, version))


async def restore(database: Database, bom_id: uuid.UUID, version: int) -> BomView:
    async with database.begin() as db:
        await repository.lock_structure(db)
        bom, item = await common.find(db, Bom, bom_id, lock=True)
        await check_version(db, "bom", bom, version)
        view = await _view(db, bom, item)
        if bom.deleted_at is None:
            return view
        used = await items.hold_items(db, {item.id, *(line.item.id for line in view.lines)})
        gone = [f"{i.code} {i.name}" for i in used.values() if i.deleted_at is not None]
        held = await repository.hold_routings(db, item.id, [r.id for r in view.routings])
        gone += [common.label(r, item) for r in view.routings if r.id not in held]
        if gone:
            raise common.uses_deleted(gone)
        await common.restore(db, bom, item)
        await _check_loop(db, item.id)
        return view


async def replace_part(
    database: Database,
    old_id: uuid.UUID,
    new_id: uuid.UUID,
    factor: Decimal,
    bom_ids: Collection[uuid.UUID],
) -> int:
    """In all of these BOMs, or in none (FR-MFD-11). The number of BOMs that had the part."""
    if old_id == new_id:
        raise wrong("new_item_id")
    async with database.begin() as db:
        await repository.lock_structure(db)
        new = (await items.hold_items(db, [new_id])).get(new_id)
        if new is None or new.deleted_at is not None:
            raise wrong("new_item_id")
        changed: list[uuid.UUID] = []
        for bom, item in await repository.lock_recipes(db, Bom, bom_ids):
            view = await _view(db, bom, item)
            if bom.deleted_at is not None or all(v.item.id != old_id for v in view.lines):
                continue
            lines = _stored(view)
            for line, shown in zip(lines, view.lines, strict=True):
                if line["item_id"] != old_id:
                    continue
                conversion = shown.conversion.quantity if shown.conversion else Decimal(1)
                quantity = part_quantity(line["quantity"], factor, conversion)
                if quantity == 0:
                    raise wrong("factor", "too_small")
                if quantity >= 10**14:
                    raise wrong("factor")
                line |= {
                    "item_id": new.id,
                    "unit_id": new.unit_id,
                    "sub_unit": None,
                    "quantity": quantity,
                }
            before = common.head_of(bom)
            await repository.replace_lines(db, bom.id, lines)
            await _next_version(db, bom, item)
            await common.record_changed(db, bom, item, before)
            changed.append(item.id)
        # Each of them now leads to the new part: one search below that finds every loop.
        products = set(changed)
        way = [new_id] if new_id in products else await _way(db, new_id, products)
        if way:
            raise await _loop(db, [way[-1], *way])
        return len(changed)


# ---- all levels


@dataclass(frozen=True)
class TreeRow:
    number: str  # "2.1": the first part of the second one
    level: int
    item: Item
    unit_name: str
    quantity: Decimal
    bom: Bom | None  # that it is made with


async def below(
    db: AsyncSession, bom_id: uuid.UUID
) -> tuple[dict[uuid.UUID, list[LineView]], dict[uuid.UUID, Bom]]:
    """(lines by BOM, BOM by the made item that it is used for), over all levels"""
    lines: dict[uuid.UUID, list[LineView]] = {}
    made_with: dict[uuid.UUID, Bom] = {}
    looked_up: set[uuid.UUID] = set()
    new = await _lines(db, [bom_id])
    while new:  # level by level, every item once
        lines |= new
        parts = {v.item.id for views in new.values() for v in views if v.item.source == "made"}
        found = await repository.first_boms(db, parts - looked_up)
        looked_up |= parts
        made_with |= found
        new = await _lines(db, [b.id for b in found.values()])
    return lines, made_with


async def tree(
    database: Database, bom_id: uuid.UUID, pieces: Decimal
) -> tuple[list[TreeRow], bool]:
    """(rows from the top to the bottom, whether some are left out) (FR-MFD-10)"""
    async with database.begin() as db:
        await common.find(db, Bom, bom_id)
        lines, made_with = await below(db, bom_id)
    rows: list[TreeRow] = []

    def add(owner: uuid.UUID, count: Decimal, above: str, depth: int) -> bool:
        for n, view in enumerate(lines.get(owner, []), 1):
            if len(rows) >= MOST_ROWS:
                return True
            conversion = view.conversion.quantity if view.conversion else Decimal(1)
            quantity = part_quantity(view.line.quantity, count, conversion)
            sub = made_with.get(view.item.id) if view.item.source == "made" else None
            rows.append(TreeRow(f"{above}{n}", depth, view.item, view.unit_name, quantity, sub))
            if sub and add(sub.id, quantity, f"{above}{n}.", depth + 1):
                return True
        return False

    return rows, add(bom_id, pieces, "", 1)


async def _lines(
    db: AsyncSession, bom_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, list[LineView]]:
    found: dict[uuid.UUID, list[LineView]] = {}
    for row in await repository.lines_of(db, bom_ids):
        found.setdefault(row[0].bom_id, []).append(LineView(*row))
    return found
