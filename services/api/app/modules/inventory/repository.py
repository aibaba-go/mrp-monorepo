"""SQL of the inventory module."""

import uuid
from collections.abc import Collection, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, Date, Row, Select, func, insert, literal, select, type_coerce
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.lists import Column, ListQuery, read_page
from app.modules.inventory.models import (
    LEFT,
    REMAINING,
    USED_FIRST,
    Booking,
    Location,
    Lot,
    StockMove,
    WriteOff,
)
from app.modules.items.service import Item, Unit

# ---- locations


async def list_locations(db: AsyncSession) -> Sequence[Row[Location, int]]:
    """Each with the number of lots that are there."""
    filled = (
        select(func.count())
        .where(Lot.tenant_id == Location.tenant_id, Lot.location_id == Location.id, REMAINING > 0)
        .correlate(Location)
        .scalar_subquery()
    )
    present = select(Location, filled).where(Location.deleted_at.is_(None))
    return (await db.execute(present.order_by(Location.code))).all()


async def location_by_id(
    db: AsyncSession, location_id: uuid.UUID, *, lock: bool = False
) -> Location | None:
    """`lock`: to change it. Otherwise nobody deletes it until the end of the transaction."""
    statement = select(Location).where(Location.id == location_id).with_for_update(read=not lock)
    fresh = statement.execution_options(populate_existing=True)
    return (await db.execute(fresh)).scalar_one_or_none()


async def location_by_code(db: AsyncSession, code: str, *, hold: bool = False) -> Location | None:
    """`hold`: nobody deletes it until the end of the transaction."""
    statement = select(Location).where(Location.code == code, Location.deleted_at.is_(None))
    if hold:
        statement = statement.with_for_update(read=True)
    return (await db.execute(statement)).scalar_one_or_none()


async def add_first_location(db: AsyncSession, tenant_id: uuid.UUID, code: str) -> None:
    """Of a new company; as mrp_auth, which may add here but not read."""
    table = Location.metadata.tables["mrp.location"]
    await db.execute(insert(table).values(tenant_id=tenant_id, code=code).inline())


# ---- lots; each with its item, the name of the unit, its place, and the lot it was split from

_Origin = aliased(Lot)
BOOKED = (
    select(func.coalesce(func.sum(Booking.quantity), 0))
    .where(Booking.tenant_id == Lot.tenant_id, Booking.lot_id == Lot.id)
    .correlate(Lot)
    .scalar_subquery()
)
_LOTS = (
    select(Lot, Item, Unit.name, Location, _Origin.code, BOOKED)
    .join(Item, (Item.tenant_id == Lot.tenant_id) & (Item.id == Lot.item_id))
    .join(Unit, (Unit.tenant_id == Lot.tenant_id) & (Unit.id == Lot.unit_id))
    .join(Location, (Location.tenant_id == Lot.tenant_id) & (Location.id == Lot.location_id))
    .outerjoin(_Origin, (_Origin.tenant_id == Lot.tenant_id) & (_Origin.id == Lot.split_from_id))
)
type LotRow = Row[Lot, Item, str, Location, str, Decimal]  # the code may be None


async def list_lots(
    db: AsyncSession, conditions: Sequence[ColumnElement[bool]], query: ListQuery, *, costs: bool
) -> tuple[Sequence[LotRow], int, bool]:
    sortable: dict[str, Column] = {
        "code": Lot.code,
        "item": func.lower(Item.name),
        "location": Location.code,
        "remaining": REMAINING,
        "received_at": Lot.received_at,
        "expected_on": func.coalesce(Lot.expected_on, literal(date.max, Date)),
    }
    if costs:  # the order tells about the values as well
        sortable["value"] = Lot.remaining_value
    return await read_page(
        db,
        _LOTS.where(*conditions),
        query,
        sortable=sortable,
        default_sort="-code",
        searched=[Lot.code, Item.code, Item.name, Location.code, Lot.notes],
        row_id=Lot.id,
    )


async def lot_by_id(db: AsyncSession, lot_id: uuid.UUID) -> LotRow | None:
    return (await db.execute(_LOTS.where(Lot.id == lot_id))).one_or_none()


async def lots_to_change(db: AsyncSession, *conditions: ColumnElement[bool]) -> Sequence[Lot]:
    """Locked, as they are after waiting, in the order in which they are used (BR-INV-006)."""
    statement = select(Lot).where(*conditions).order_by(*USED_FIRST).with_for_update()
    fresh = statement.execution_options(populate_existing=True)
    return (await db.execute(fresh)).scalars().all()


async def lots_by_id(db: AsyncSession, ids: Collection[uuid.UUID]) -> list[tuple[Lot, Location]]:
    here = (Location.tenant_id == Lot.tenant_id) & (Location.id == Lot.location_id)
    rows = await db.execute(select(Lot, Location).join(Location, here).where(Lot.id.in_(ids)))
    return [(lot, location) for lot, location in rows.all()]


async def lots_there(
    db: AsyncSession, *conditions: ColumnElement[bool], limit: int | None = None
) -> Sequence[Lot]:
    """Those with goods, the first to be used first; to read."""
    statement = select(Lot).where(*conditions, REMAINING > 0).order_by(Lot.received_at, Lot.id)
    return (await db.execute(statement.limit(limit))).scalars().all()


async def lot_has_code(db: AsyncSession, code: str) -> bool:
    return (await db.execute(select(Lot.id).where(Lot.code == code))).first() is not None


async def newest_lot(db: AsyncSession, item_id: uuid.UUID) -> Lot | None:
    statement = (
        select(Lot)
        .where(Lot.item_id == item_id, Lot.status == "received", Lot.expected_quantity.is_(None))
        .order_by(Lot.received_at.desc(), Lot.id.desc())
        .limit(1)
    )
    return (await db.execute(statement)).scalar_one_or_none()


async def lot_with_parts(db: AsyncSession, lot_id: uuid.UUID) -> Sequence[Lot]:
    """The lot, what was moved out of it, and what was moved out of that; locked."""
    family = select(Lot.id).where(Lot.id == lot_id).cte("family", recursive=True)
    family = family.union(select(Lot.id).join(family, Lot.split_from_id == family.c.id))
    return await lots_to_change(db, Lot.id.in_(select(family.c.id)))


async def origin(
    db: AsyncSession, lot_id: uuid.UUID
) -> tuple[set[uuid.UUID], tuple[str, uuid.UUID] | None]:
    """All lots that were one lot with this one in the beginning, and the document with which that
    came; None: somebody has entered it by hand."""
    above = select(Lot.id, Lot.split_from_id).where(Lot.id == lot_id)
    above = above.cte("above", recursive=True)
    upper = select(Lot.id, Lot.split_from_id).join(above, Lot.id == above.c.split_from_id)
    above = above.union(upper)
    first = await db.scalar(select(above.c.id).where(above.c.split_from_id.is_(None)))
    family = select(Lot.id).where(Lot.id == first).cte("family", recursive=True)
    family = family.union(select(Lot.id).join(family, Lot.split_from_id == family.c.id))
    lots = set((await db.scalars(select(family.c.id))).all())
    came = (
        select(StockMove.document_kind, StockMove.document_id)
        .where(
            StockMove.lot_id == first,
            StockMove.reason.in_(("purchase", "production")),
            StockMove.document_id.is_not(None),
        )
        .order_by(StockMove.id)
        .limit(1)
    )
    kind, document_id = (await db.execute(came)).one_or_none() or (None, None)
    return lots, (kind, document_id) if kind and document_id else None


async def was_split(db: AsyncSession, lot_id: uuid.UUID) -> bool:
    return (await db.execute(select(Lot.id).where(Lot.split_from_id == lot_id))).first() is not None


async def entered_quantity(db: AsyncSession, lot_id: uuid.UUID) -> Decimal | None:
    entry = select(StockMove.quantity).where(
        StockMove.lot_id == lot_id, StockMove.reason == "manual"
    )
    return (await db.execute(entry)).scalar_one_or_none()


async def stock_of(db: AsyncSession, item_id: uuid.UUID) -> tuple[Decimal, Decimal]:
    """(on hand, value)"""
    sums = select(
        func.coalesce(func.sum(REMAINING), 0), func.coalesce(func.sum(Lot.remaining_value), 0)
    )
    row = (await db.execute(sums.where(Lot.item_id == item_id))).one()
    return row[0], row[1]


async def below_reorder_point(
    db: AsyncSession, item_ids: Collection[uuid.UUID] | None
) -> Sequence[Row[Item, str, Decimal]]:
    """(item, unit, projected available) (BR-INV-004, 014)"""

    def total(column: ColumnElement[Decimal], *conditions: ColumnElement[bool]) -> Any:
        found = select(func.coalesce(func.sum(column), 0)).where(*conditions)
        return found.correlate(Item).scalar_subquery()

    there = total(LEFT, Lot.tenant_id == Item.tenant_id, Lot.item_id == Item.id)
    promised = total(
        type_coerce(Booking.quantity, Booking.quantity.type),
        Booking.tenant_id == Item.tenant_id,
        Booking.item_id == Item.id,
    )
    projected = there - promised
    statement = (
        select(Item, Unit.name, projected)
        .join(Unit, (Unit.tenant_id == Item.tenant_id) & (Unit.id == Item.unit_id))
        .where(
            Item.reorder_point.is_not(None),
            Item.state == "active",
            Item.deleted_at.is_(None),
            projected < Item.reorder_point,
        )
        .order_by(Item.code)
    )
    if item_ids is not None:
        statement = statement.where(Item.id.in_(item_ids))
    return (await db.execute(statement)).all()


# ---- write-offs

_WRITE_OFFS = (
    select(WriteOff, Lot, Item, Unit.name)
    .join(Lot, (Lot.tenant_id == WriteOff.tenant_id) & (Lot.id == WriteOff.lot_id))
    .join(Item, (Item.tenant_id == Lot.tenant_id) & (Item.id == Lot.item_id))
    .join(Unit, (Unit.tenant_id == Lot.tenant_id) & (Unit.id == Lot.unit_id))
)
type WriteOffRow = Row[WriteOff, Lot, Item, str]


async def list_write_offs(
    db: AsyncSession, conditions: Sequence[ColumnElement[bool]], query: ListQuery
) -> tuple[Sequence[WriteOffRow], int, bool]:
    return await read_page(
        db,
        _WRITE_OFFS.where(*conditions),
        query,
        sortable={"code": WriteOff.code, "at": WriteOff.written_off_at},
        default_sort="-code",
        searched=[WriteOff.code, WriteOff.note, Lot.code, Item.code, Item.name],
        row_id=WriteOff.id,
    )


async def write_off_by_id(
    db: AsyncSession, write_off_id: uuid.UUID, *, lock: bool = False
) -> WriteOffRow | None:
    statement: Select[WriteOff, Lot, Item, str] = _WRITE_OFFS.where(WriteOff.id == write_off_id)
    if lock:
        statement = statement.with_for_update(of=WriteOff).execution_options(populate_existing=True)
    return (await db.execute(statement)).one_or_none()


async def write_off_has_code(db: AsyncSession, code: str) -> bool:
    statement = select(WriteOff.id).where(WriteOff.code == code)
    return (await db.execute(statement)).first() is not None


async def locations_by_id(
    db: AsyncSession, ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, Location]:
    found = (await db.execute(select(Location).where(Location.id.in_(ids)))).scalars()
    return {one.id: one for one in found}
