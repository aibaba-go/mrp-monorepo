"""SQL of the recipes module."""

import uuid
from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, Row, delete, func, insert, select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.lists import ListQuery, read_page
from app.modules.items.service import Item, Unit, UnitConversion
from app.modules.recipes.models import (
    Bom,
    BomLine,
    BomRouting,
    Operation,
    RecipeVersion,
    Routing,
    WorkCenter,
)

type Recipe = Bom | Routing

# ---- work centers


async def list_work_centers(db: AsyncSession) -> Sequence[WorkCenter]:
    order = (func.lower(WorkCenter.name), WorkCenter.code)
    return (await db.execute(select(WorkCenter).order_by(*order))).scalars().all()


async def work_center_by_id(
    db: AsyncSession, center_id: uuid.UUID, *, lock: bool = False
) -> WorkCenter | None:
    statement = select(WorkCenter).where(WorkCenter.id == center_id)
    if lock:
        statement = statement.with_for_update()
    return (await db.execute(statement)).scalar_one_or_none()


async def work_centers_by_id(
    db: AsyncSession, ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, WorkCenter]:
    found = await db.execute(select(WorkCenter).where(WorkCenter.id.in_(ids)))
    return {center.id: center for center in found.scalars()}


async def routings_with_work_center(
    db: AsyncSession, center_id: uuid.UUID, limit: int
) -> Sequence[Row[Routing, Item]]:
    """Also deleted ones, which could not be restored without it."""
    using = select(Operation.routing_id).where(Operation.work_center_id == center_id)
    statement = _with_item(Routing).where(Routing.id.in_(using))
    order = (Routing.deleted_at.is_not(None), Routing.code)
    return (await db.execute(statement.order_by(*order).limit(limit))).all()


# ---- BOMs and routings


def _with_item(kind: type[Recipe]) -> Any:
    return select(kind, Item).join(
        Item, (Item.tenant_id == kind.tenant_id) & (Item.id == kind.item_id)
    )


async def recipe_by_id(
    db: AsyncSession, kind: type[Recipe], recipe_id: uuid.UUID, *, lock: bool = False
) -> Any:
    """(BOM or routing, its product)"""
    statement = _with_item(kind).where(kind.id == recipe_id)
    if lock:
        statement = statement.with_for_update(of=kind)
    return (await db.execute(statement)).one_or_none()


async def has_code(db: AsyncSession, kind: type[Recipe] | type[WorkCenter], code: str) -> bool:
    return (await db.execute(select(kind.id).where(kind.code == code))).first() is not None


async def list_recipes(
    db: AsyncSession,
    kind: type[Recipe],
    conditions: Sequence[ColumnElement[bool]],
    query: ListQuery,
) -> tuple[Sequence[Any], int, bool]:
    """(BOM or routing, its product, how many lines or operations it has)"""
    part, owner = (BomLine, BomLine.bom_id) if kind is Bom else (Operation, Operation.routing_id)
    count = (
        select(func.count())
        .select_from(part)
        .where(part.tenant_id == kind.tenant_id, owner == kind.id)
        .correlate(kind)
        .scalar_subquery()
    )
    return await read_page(
        db,
        _with_item(kind).add_columns(count).where(*conditions),
        query,
        sortable={"code": kind.code, "name": func.lower(func.coalesce(kind.name, Item.name))},
        default_sort="code",
        searched=[kind.code, kind.name, Item.code, Item.name],
        row_id=kind.id,
    )


def uses_routing(routing_id: uuid.UUID) -> ColumnElement[bool]:
    return Bom.id.in_(select(BomRouting.bom_id).where(BomRouting.routing_id == routing_id))


def uses_part(item_id: uuid.UUID) -> ColumnElement[bool]:
    return Bom.id.in_(select(BomLine.bom_id).where(BomLine.item_id == item_id))


async def recipes_where(
    db: AsyncSession, kind: type[Recipe], *conditions: ColumnElement[bool], limit: int
) -> Sequence[Any]:
    """(BOM or routing, its product), not deleted, by number"""
    statement = _with_item(kind).where(kind.deleted_at.is_(None), *conditions)
    return (await db.execute(statement.order_by(kind.code).limit(limit))).all()


async def lock_recipes(
    db: AsyncSession, kind: type[Recipe], ids: Collection[uuid.UUID]
) -> Sequence[Any]:
    """In one order for everybody, so that two people never wait for each other."""
    statement = _with_item(kind).where(kind.id.in_(ids)).order_by(kind.id)
    return (await db.execute(statement.with_for_update(of=kind))).all()


# ---- operations


async def operations_of(
    db: AsyncSession, *routing_ids: uuid.UUID
) -> Sequence[Row[Operation, WorkCenter]]:
    statement = (
        select(Operation, WorkCenter)
        .join(
            WorkCenter,
            (WorkCenter.tenant_id == Operation.tenant_id)
            & (WorkCenter.id == Operation.work_center_id),
        )
        .where(Operation.routing_id.in_(routing_ids))
        .order_by(Operation.routing_id, Operation.place)
        .execution_options(populate_existing=True)  # they may just have been replaced
    )
    return (await db.execute(statement)).all()


async def first_routings(
    db: AsyncSession, bom_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, Routing]:
    """By BOM: the first by number of those that it can use (BR-CST-003)."""
    statement = (
        select(BomRouting.bom_id, Routing)
        .join(
            Routing,
            (Routing.tenant_id == BomRouting.tenant_id) & (Routing.id == BomRouting.routing_id),
        )
        .where(BomRouting.bom_id.in_(bom_ids), Routing.deleted_at.is_(None))
        .ext(distinct_on(BomRouting.bom_id))
        .order_by(BomRouting.bom_id, Routing.code)
    )
    return {row[0]: row[1] for row in await db.execute(statement)}


async def replace_operations(
    db: AsyncSession, routing_id: uuid.UUID, operations: Sequence[Mapping[str, Any]]
) -> None:
    await db.execute(delete(Operation).where(Operation.routing_id == routing_id))
    rows = [{**o, "routing_id": routing_id, "place": n} for n, o in enumerate(operations)]
    # those with an ID keep it: people without the right to see costs refer to them by it
    for some in ([r for r in rows if "id" in r], [r for r in rows if "id" not in r]):
        if some:
            await db.execute(insert(Operation), some)


# ---- lines and routings of a BOM

type LineRow = Row[BomLine, Item, str, UnitConversion]

_LINES = (
    select(BomLine, Item, Unit.name, UnitConversion)
    .join(Item, (Item.tenant_id == BomLine.tenant_id) & (Item.id == BomLine.item_id))
    .join(Unit, (Unit.tenant_id == BomLine.tenant_id) & (Unit.id == BomLine.unit_id))
    .outerjoin(
        UnitConversion,
        (UnitConversion.tenant_id == BomLine.tenant_id)
        & (UnitConversion.unit_id == BomLine.unit_id)
        & (UnitConversion.name == BomLine.sub_unit),
    )
    .order_by(BomLine.bom_id, BomLine.place)
)


async def lines_of(db: AsyncSession, bom_ids: Collection[uuid.UUID]) -> Sequence[LineRow]:
    """(line, its item, unit of the item, conversion if it has a unit of its own)"""
    statement = _LINES.where(BomLine.bom_id.in_(bom_ids))
    return (await db.execute(statement.execution_options(populate_existing=True))).all()


async def routings_of(db: AsyncSession, bom_id: uuid.UUID) -> Sequence[Routing]:
    mine = select(BomRouting.routing_id).where(BomRouting.bom_id == bom_id)
    statement = select(Routing).where(Routing.id.in_(mine)).order_by(Routing.code)
    return (await db.execute(statement)).scalars().all()


async def hold_routings(
    db: AsyncSession, item_id: uuid.UUID, ids: Collection[uuid.UUID]
) -> set[uuid.UUID]:
    """Those of the product that are not deleted; nobody deletes them until the end of the
    transaction."""
    statement = select(Routing.id).where(
        Routing.id.in_(ids), Routing.item_id == item_id, Routing.deleted_at.is_(None)
    )
    held = await db.execute(statement.order_by(Routing.id).with_for_update(read=True))
    return set(held.scalars())


async def replace_lines(
    db: AsyncSession, bom_id: uuid.UUID, lines: Sequence[Mapping[str, Any]]
) -> None:
    await db.execute(delete(BomLine).where(BomLine.bom_id == bom_id))
    rows = [{**line, "bom_id": bom_id, "place": n} for n, line in enumerate(lines)]
    if rows:
        await db.execute(insert(BomLine), rows)


async def replace_routings(
    db: AsyncSession, bom_id: uuid.UUID, item_id: uuid.UUID, ids: Collection[uuid.UUID]
) -> None:
    await db.execute(delete(BomRouting).where(BomRouting.bom_id == bom_id))
    rows = [{"bom_id": bom_id, "item_id": item_id, "routing_id": one} for one in ids]
    if rows:
        await db.execute(insert(BomRouting), rows)


# ---- the structure over several BOMs


async def lock_structure(db: AsyncSession) -> None:
    """One change of BOMs at a time in a company, until the end of the transaction: two that
    close a loop together would not see each other. Before any other lock."""
    await db.execute(
        text(
            "SELECT pg_advisory_xact_lock("
            "hashtextextended('boms:' || mrp.current_tenant_id()::text, 0))"
        )
    )


async def parts_of_products(
    db: AsyncSession, item_ids: Collection[uuid.UUID]
) -> Sequence[Row[uuid.UUID, uuid.UUID]]:
    """(product, part) over all BOMs of these products that are not deleted"""
    statement = (
        select(Bom.item_id, BomLine.item_id)
        .join(BomLine, (BomLine.tenant_id == Bom.tenant_id) & (BomLine.bom_id == Bom.id))
        .where(Bom.item_id.in_(item_ids), Bom.deleted_at.is_(None))
        .distinct()
    )
    return (await db.execute(statement)).all()


async def boms_by_id(db: AsyncSession, ids: Collection[uuid.UUID]) -> Sequence[Bom]:
    if not ids:
        return ()
    return (await db.execute(select(Bom).where(Bom.id.in_(ids)))).scalars().all()


async def first_boms(db: AsyncSession, item_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, Bom]:
    """By product: its first BOM by number (BR-MFG-006)."""
    statement = (
        select(Bom)
        .where(Bom.item_id.in_(item_ids), Bom.deleted_at.is_(None))
        .ext(distinct_on(Bom.item_id))
        .order_by(Bom.item_id, Bom.code)
    )
    return {bom.item_id: bom for bom in (await db.execute(statement)).scalars()}


# ---- versions


def _of(recipe: Recipe) -> ColumnElement[bool]:
    column = RecipeVersion.bom_id if isinstance(recipe, Bom) else RecipeVersion.routing_id
    return column == recipe.id


async def list_versions(
    db: AsyncSession, recipe: Recipe
) -> Sequence[Row[int, datetime, str, str | None]]:
    """All of them, without their content."""
    columns = (
        RecipeVersion.number,
        RecipeVersion.at,
        RecipeVersion.actor_kind,
        RecipeVersion.actor_name,
    )
    statement = select(*columns).where(_of(recipe)).order_by(RecipeVersion.number.desc())
    return (await db.execute(statement)).all()


async def version_by_number(db: AsyncSession, recipe: Recipe, number: int) -> RecipeVersion | None:
    statement = select(RecipeVersion).where(_of(recipe), RecipeVersion.number == number)
    return (await db.execute(statement)).scalar_one_or_none()
