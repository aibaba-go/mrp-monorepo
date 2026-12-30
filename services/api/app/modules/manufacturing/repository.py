"""SQL of manufacturing orders."""

import uuid
from collections.abc import Collection, Sequence
from typing import Any

from sqlalchemy import ColumnElement, Row, exists, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.lists import ListQuery, read_page
from app.modules.items.service import Item, Unit
from app.modules.manufacturing.models import (
    ManufacturingOperation,
    ManufacturingOrder,
    ManufacturingPart,
)

_WITH_ITEM = (
    select(ManufacturingOrder, Item, Unit.name)
    .join(
        Item,
        (Item.tenant_id == ManufacturingOrder.tenant_id) & (Item.id == ManufacturingOrder.item_id),
    )
    .join(Unit, (Unit.tenant_id == Item.tenant_id) & (Unit.id == Item.unit_id))
)
OPEN = ManufacturingOrder.status.in_(("new", "in_progress"))


async def list_orders(
    db: AsyncSession, conditions: Sequence[ColumnElement[bool]], query: ListQuery
) -> tuple[Sequence[Row[ManufacturingOrder, Item, str]], int, bool]:
    return await read_page(
        db,
        _WITH_ITEM.where(*conditions),
        query,
        sortable={
            "code": ManufacturingOrder.code,
            "due_on": ManufacturingOrder.due_on,
            "item": Item.name,
        },
        default_sort="-code",
        searched=[ManufacturingOrder.code, Item.code, Item.name],
        row_id=ManufacturingOrder.id,
    )


async def order_by_id(
    db: AsyncSession, order_id: uuid.UUID, *, lock: bool = False
) -> tuple[ManufacturingOrder, Item, str] | None:
    statement = _WITH_ITEM.where(ManufacturingOrder.id == order_id)
    if lock:
        statement = statement.with_for_update(of=ManufacturingOrder)
        statement = statement.execution_options(populate_existing=True)
    row = (await db.execute(statement)).one_or_none()
    return (row[0], row[1], row[2]) if row else None


async def order_has_code(db: AsyncSession, code: str) -> bool:
    found = select(ManufacturingOrder.id).where(ManufacturingOrder.code == code)
    return (await db.execute(found)).first() is not None


async def codes(db: AsyncSession, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    found = select(ManufacturingOrder.id, ManufacturingOrder.code)
    rows = await db.execute(found.where(ManufacturingOrder.id.in_(ids)))
    return {order_id: code for order_id, code in rows.all()}


async def children(db: AsyncSession, order_id: uuid.UUID) -> list[tuple[uuid.UUID, str]]:
    found = select(ManufacturingOrder.id, ManufacturingOrder.code)
    mine = found.where(ManufacturingOrder.parent_id == order_id).order_by(ManufacturingOrder.code)
    return [(one, code) for one, code in (await db.execute(mine)).all()]


async def orders_where(db: AsyncSession, *conditions: ColumnElement[bool]) -> Sequence[Any]:
    """(order, product) of up to eleven: ten are shown."""
    statement = _WITH_ITEM.where(*conditions).order_by(ManufacturingOrder.code).limit(11)
    return (await db.execute(statement)).all()


def has_part(condition: ColumnElement[bool]) -> ColumnElement[bool]:
    return exists().where(
        ManufacturingPart.tenant_id == ManufacturingOrder.tenant_id,
        ManufacturingPart.order_id == ManufacturingOrder.id,
        condition,
    )


async def parts_of(
    db: AsyncSession, order_ids: Collection[uuid.UUID]
) -> list[tuple[ManufacturingPart, Item, str]]:
    part = ManufacturingPart
    statement = (
        select(part, Item, Unit.name)
        .join(Item, (Item.tenant_id == part.tenant_id) & (Item.id == part.item_id))
        .join(Unit, (Unit.tenant_id == part.tenant_id) & (Unit.id == part.unit_id))
        .where(part.order_id.in_(order_ids))
        .order_by(part.order_id, part.place, part.id)
        .execution_options(populate_existing=True)
    )
    return [(one, item, unit) for one, item, unit in (await db.execute(statement)).all()]


async def done_of(db: AsyncSession, order_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    done = select(ManufacturingOrder.id).where(ManufacturingOrder.status == "done")
    return set((await db.scalars(done.where(ManufacturingOrder.id.in_(order_ids)))).all())


async def operations_of(db: AsyncSession, order_id: uuid.UUID) -> Sequence[ManufacturingOperation]:
    mine = ManufacturingOperation.order_id == order_id
    statement = select(ManufacturingOperation).where(mine).order_by(ManufacturingOperation.place)
    return (await db.execute(statement)).scalars().all()


def touch(order: ManufacturingOrder) -> None:
    """Raises the version although no field of its own has changed."""
    flag_modified(order, "status")
