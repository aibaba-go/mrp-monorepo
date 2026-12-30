"""SQL of purchase orders."""

import uuid
from collections.abc import Collection, Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, Date, Row, and_, delete, exists, func, insert, literal, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.lists import ListQuery, read_page
from app.modules.items.service import Item, Unit
from app.modules.purchasing.models import PurchaseOrder, PurchaseOrderLine, Vendor

_WITH_VENDOR = select(PurchaseOrder, Vendor).join(
    Vendor,
    (Vendor.tenant_id == PurchaseOrder.tenant_id) & (Vendor.id == PurchaseOrder.vendor_id),
)
# What still counts: a canceled order keeps nothing from being deleted.
ALIVE = (PurchaseOrder.deleted_at.is_(None), PurchaseOrder.status != "canceled")
_LINE_OF = (
    PurchaseOrderLine.tenant_id == PurchaseOrder.tenant_id,
    PurchaseOrderLine.order_id == PurchaseOrder.id,
)


def _lines(*conditions: ColumnElement[bool]) -> ColumnElement[int]:
    return (
        select(func.count())
        .where(*_LINE_OF, *conditions)
        .correlate(PurchaseOrder)
        .scalar_subquery()
    )


# When the next of its goods are expected; of a received order the day that it had.
_NEXT_ON = func.coalesce(
    select(func.min(func.coalesce(PurchaseOrderLine.expected_on, PurchaseOrder.expected_on)))
    .where(*_LINE_OF, PurchaseOrderLine.received_at.is_(None))
    .correlate(PurchaseOrder)
    .scalar_subquery(),
    PurchaseOrder.expected_on,
)


async def list_orders(
    db: AsyncSession, conditions: Sequence[ColumnElement[bool]], query: ListQuery
) -> tuple[Sequence[Row[PurchaseOrder, Vendor, int, int, date | None]], int, bool]:
    """With the number of its lines and of those that were received, and its next day."""
    never = literal(date.max, Date)
    names = (
        select(func.string_agg(Item.code + " " + Item.name, " "))
        .join(
            PurchaseOrderLine,
            (PurchaseOrderLine.tenant_id == Item.tenant_id)
            & (PurchaseOrderLine.item_id == Item.id),
        )
        .where(*_LINE_OF)
        .correlate(PurchaseOrder)
        .scalar_subquery()
    )
    received = PurchaseOrderLine.received_at.is_not(None)
    return await read_page(
        db,
        _WITH_VENDOR.add_columns(_lines(), _lines(received), _NEXT_ON).where(*conditions),
        query,
        sortable={
            "code": PurchaseOrder.code,
            "expected_on": func.coalesce(_NEXT_ON, never),
        },
        default_sort="-code",
        searched=[
            PurchaseOrder.code,
            PurchaseOrder.vendor_reference,
            Vendor.name,
            Vendor.other_name,
            names,
        ],
        row_id=PurchaseOrder.id,
    )


async def order_by_id(
    db: AsyncSession, order_id: uuid.UUID, *, lock: bool = False
) -> tuple[PurchaseOrder, Vendor] | None:
    statement = _WITH_VENDOR.where(PurchaseOrder.id == order_id)
    if lock:
        statement = statement.with_for_update(of=PurchaseOrder)
        statement = statement.execution_options(populate_existing=True)
    row = (await db.execute(statement)).one_or_none()
    return (row[0], row[1]) if row else None


async def order_has_code(db: AsyncSession, code: str) -> bool:
    found = await db.execute(select(PurchaseOrder.id).where(PurchaseOrder.code == code))
    return found.first() is not None


async def orders_where(
    db: AsyncSession, *conditions: ColumnElement[bool]
) -> Sequence[Row[PurchaseOrder, Vendor]]:
    """Up to eleven: ten are shown."""
    statement = _WITH_VENDOR.where(*conditions).order_by(PurchaseOrder.code).limit(11)
    return (await db.execute(statement)).all()


async def codes(db: AsyncSession, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    found = select(PurchaseOrder.id, PurchaseOrder.code).where(PurchaseOrder.id.in_(ids))
    return {order_id: code for order_id, code in (await db.execute(found)).all()}


def has_line(condition: ColumnElement[bool]) -> ColumnElement[bool]:
    return exists().where(*_LINE_OF, condition)


async def lines_of(
    db: AsyncSession, order_id: uuid.UUID
) -> list[tuple[PurchaseOrderLine, Item | None, str]]:
    """In their order; of a line that came in parts, what has come before the rest."""
    line = PurchaseOrderLine
    statement = (
        select(line, Item, Unit.name)
        .join(Unit, (Unit.tenant_id == line.tenant_id) & (Unit.id == line.unit_id))
        .outerjoin(Item, (Item.tenant_id == line.tenant_id) & (Item.id == line.item_id))
        .where(line.order_id == order_id)
        .order_by(line.place, line.received_at.asc().nulls_last(), line.id)
        .execution_options(populate_existing=True)
    )
    rows = (await db.execute(statement)).all()
    return [(one, item, unit_name) for one, item, unit_name in rows]


async def save_lines(
    db: AsyncSession,
    order_id: uuid.UUID,
    lines: Sequence[Mapping[str, Any]],
    present: Sequence[PurchaseOrderLine] = (),
) -> None:
    """Those with an ID stay the same lines; those that are left out go."""
    placed = [{**line, "place": place} for place, line in enumerate(lines)]
    kept = {line["id"]: line for line in placed if line["id"] is not None}
    if gone := [line.id for line in present if line.id not in kept]:
        await db.execute(delete(PurchaseOrderLine).where(PurchaseOrderLine.id.in_(gone)))
    for line in present:
        for name, value in kept.get(line.id, {}).items():
            if getattr(line, name) != value:  # writes nothing for those that stay as they are
                setattr(line, name, value)
    await db.flush()
    new = [
        {name: value for name, value in line.items() if name != "id"} | {"order_id": order_id}
        for line in placed
        if line["id"] is None
    ]
    if new:
        await db.execute(insert(PurchaseOrderLine), new)


async def orders_by_id(db: AsyncSession, ids: Collection[uuid.UUID]) -> list[PurchaseOrder]:
    found = select(PurchaseOrder).where(PurchaseOrder.id.in_(ids)).order_by(PurchaseOrder.code)
    return list((await db.execute(found)).scalars())


async def in_new_orders(
    db: AsyncSession, item_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, Decimal]:
    """By item, in stock units: what is in orders that were not sent yet."""
    line = PurchaseOrderLine
    statement = (
        select(line.item_id, func.sum(func.round(line.quantity * line.conversion, 4)))
        .join(PurchaseOrder, and_(*_LINE_OF))
        .where(
            line.item_id.in_(item_ids),
            PurchaseOrder.status == "new",
            PurchaseOrder.deleted_at.is_(None),
        )
        .group_by(line.item_id)
    )
    return {item_id: total for item_id, total in (await db.execute(statement)).all() if item_id}


def touch(order: PurchaseOrder) -> None:
    """Raises the version although no field of its own has changed."""
    flag_modified(order, "status")
