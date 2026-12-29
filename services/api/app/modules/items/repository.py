"""SQL of the items module."""

import uuid
from collections import defaultdict
from collections.abc import Collection, Sequence

from sqlalchemy import ColumnElement, Row, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.lists import Column, ListQuery, read_page
from app.modules.items.models import Item, ItemGroup, Unit, UnitConversion

# ---- items; each with its group and the name of its unit

_ITEMS = (
    select(Item, ItemGroup, Unit.name)
    .join(ItemGroup, (ItemGroup.tenant_id == Item.tenant_id) & (ItemGroup.id == Item.group_id))
    .join(Unit, (Unit.tenant_id == Item.tenant_id) & (Unit.id == Item.unit_id))
)


async def list_items(
    db: AsyncSession, conditions: Sequence[ColumnElement[bool]], query: ListQuery, *, prices: bool
) -> tuple[Sequence[Row[Item, ItemGroup, str]], int, bool]:
    sortable: dict[str, Column] = {"code": Item.code, "name": func.lower(Item.name)}
    if prices:  # the order tells about the prices as well
        sortable["selling_price"] = func.coalesce(Item.selling_price, 0)
    return await read_page(
        db,
        _ITEMS.where(*conditions),
        query,
        sortable=sortable,
        default_sort="code",
        searched=[Item.code, Item.name, Item.barcode],
        row_id=Item.id,
    )


async def item_by_id(
    db: AsyncSession, item_id: uuid.UUID, *, lock: bool = False
) -> Row[Item, ItemGroup, str] | None:
    statement = _ITEMS.where(Item.id == item_id)
    if lock:
        statement = statement.with_for_update(of=Item)
    return (await db.execute(statement)).one_or_none()


async def hold_items(db: AsyncSession, ids: Collection[uuid.UUID]) -> Sequence[Item]:
    """In one order for everybody, so that two people never wait for each other. As they are
    after waiting, also those that the transaction has read before."""
    statement = select(Item).where(Item.id.in_(ids)).order_by(Item.id).with_for_update(read=True)
    fresh = statement.execution_options(populate_existing=True)
    return (await db.execute(fresh)).scalars().all()


async def item_has_code(db: AsyncSession, code: str) -> bool:
    return (await db.execute(select(Item.id).where(Item.code == code))).first() is not None


async def items_where(
    db: AsyncSession, *conditions: ColumnElement[bool], limit: int
) -> Sequence[Item]:
    """By number; those that are not deleted come first."""
    order = (Item.deleted_at.is_not(None), Item.code)
    statement = select(Item).where(*conditions).order_by(*order).limit(limit)
    return (await db.execute(statement)).scalars().all()


# ---- groups


async def list_groups(db: AsyncSession) -> Sequence[ItemGroup]:
    order = (func.lower(ItemGroup.name), ItemGroup.code)
    return (await db.execute(select(ItemGroup).order_by(*order))).scalars().all()


async def group_by_id(
    db: AsyncSession, group_id: uuid.UUID, *, lock: bool = False
) -> ItemGroup | None:
    statement = select(ItemGroup).where(ItemGroup.id == group_id)
    if lock:
        statement = statement.with_for_update()
    return (await db.execute(statement)).scalar_one_or_none()


async def group_has_code(db: AsyncSession, code: str) -> bool:
    statement = select(ItemGroup.id).where(ItemGroup.code == code)
    return (await db.execute(statement)).first() is not None


# ---- units


async def list_units(db: AsyncSession) -> list[tuple[Unit, Sequence[UnitConversion]]]:
    conversions: defaultdict[uuid.UUID, list[UnitConversion]] = defaultdict(list)
    order = (UnitConversion.quantity, UnitConversion.name)
    for conversion in (await db.execute(select(UnitConversion).order_by(*order))).scalars():
        conversions[conversion.unit_id].append(conversion)
    units = await db.execute(select(Unit).order_by(func.lower(Unit.name), Unit.name))
    return [(unit, conversions[unit.id]) for unit in units.scalars()]


async def unit_by_id(
    db: AsyncSession, unit_id: uuid.UUID, *, lock: bool = False
) -> tuple[Unit, Sequence[UnitConversion]] | None:
    statement = select(Unit).where(Unit.id == unit_id)
    if lock:
        statement = statement.with_for_update()
    unit = (await db.execute(statement)).scalar_one_or_none()
    if unit is None:
        return None
    order = (UnitConversion.quantity, UnitConversion.name)
    own = select(UnitConversion).where(UnitConversion.unit_id == unit_id).order_by(*order)
    return unit, (await db.execute(own)).scalars().all()


# ---- a new company; as mrp_auth, which may add here but not read


async def add_first_records(
    db: AsyncSession, tenant_id: uuid.UUID, units: Sequence[str], group: tuple[str, str]
) -> None:
    # statements on the tables themselves, as the ORM would read the new rows back
    named = [{"tenant_id": tenant_id, "name": name} for name in units]
    await db.execute(insert(Unit.metadata.tables["mrp.unit"]).values(named))
    first = {"tenant_id": tenant_id, "code": group[0], "name": group[1]}
    await db.execute(insert(Unit.metadata.tables["mrp.item_group"]).values(first).inline())
