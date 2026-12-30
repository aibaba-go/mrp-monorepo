"""Goods that are kept for somebody, and what somebody waits for (FR-INV-04, 05).

A booking with a lot keeps goods of it; one without a lot is a gap. Whoever calls anything here
that writes holds the locks of the items (`service.lock_items`), so nothing else changes their
lots or bookings meanwhile.
"""

import uuid
from collections.abc import Awaitable, Callable, Collection, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import ColumnElement, Subquery, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import utcnow
from app.core.errors import AppError, wrong
from app.core.fields import plain
from app.modules.inventory.models import LEFT, USED_FIRST, Booking, Location, Lot
from app.modules.items.service import Item, Unit

# Who needs goods is known by later modules, which `main.py` introduces (DES-001 §3.2).
type Follow = Callable[[AsyncSession, Collection[uuid.UUID]], Awaitable[None]]
type Names = Callable[[AsyncSession, Collection[uuid.UUID]], Awaitable[dict[uuid.UUID, str]]]
type Owner = tuple[str, uuid.UUID]  # kind of order, and which one
_follow: dict[str, Follow] = {}
_names: dict[str, Names] = {}


def work_for(kind: str, follow: Follow, names: Names) -> None:
    """Orders of this kind book goods. `follow` is told whose goods have changed and ignores those
    of others, `names` tells the numbers of the orders."""
    _follow[kind], _names[kind] = follow, names


async def tell(db: AsyncSession, order_ids: Collection[uuid.UUID]) -> None:
    for follow in _follow.values():
        if order_ids:
            await follow(db, order_ids)


async def names_of(db: AsyncSession, order_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    found: dict[uuid.UUID, str] = {}
    for names in _names.values():
        if order_ids:
            found |= await names(db, order_ids)
    return found


@dataclass(frozen=True)
class Need:
    order_id: uuid.UUID
    line_id: uuid.UUID
    item_id: uuid.UUID
    needed_on: date | None
    asked_at: datetime | None = None  # None: since the line has anything, or now
    order_kind: str = "customer_order"


@dataclass(frozen=True)
class Kept:
    booking: Booking
    lot_code: str
    location_code: str
    expected_on: date | None  # None: it is there
    unit_cost: Decimal = Decimal(0)


@dataclass(frozen=True)
class Goods:
    """Of one line of an order."""

    kept: list[Kept] = field(default_factory=list)
    missing: Decimal = Decimal(0)

    @property
    def booked(self) -> Decimal:
        return sum((one.booking.quantity for one in self.kept), Decimal(0))

    @property
    def there(self) -> Decimal:
        """Of what is booked."""
        here = (one.booking.quantity for one in self.kept if one.expected_on is None)
        return sum(here, Decimal(0))

    @property
    def last_on(self) -> date | None:
        """When the last of what is still coming is expected."""
        return max((one.expected_on for one in self.kept if one.expected_on), default=None)

    @property
    def first_on(self) -> date | None:
        """When the first of it is expected; before today: it is late."""
        return min((one.expected_on for one in self.kept if one.expected_on), default=None)


NOTHING = Goods()


# ---- reading

# Who gets goods first (BR-INV-011, P-07).
_URGENT = (Booking.needed_on.asc().nulls_last(), Booking.asked_at, Booking.id)


async def _rows(db: AsyncSession, *conditions: ColumnElement[bool]) -> Sequence[Booking]:
    statement = select(Booking).where(*conditions).order_by(*_URGENT)
    fresh = statement.execution_options(populate_existing=True)
    return (await db.execute(fresh)).scalars().all()


async def of_lines(db: AsyncSession, line_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, Goods]:
    if not line_ids:
        return {}
    statement = (
        select(Booking, Lot.code, Location.code, Lot.expected_on, Lot.unit_cost)
        .outerjoin(Lot, (Lot.tenant_id == Booking.tenant_id) & (Lot.id == Booking.lot_id))
        .outerjoin(
            Location, (Location.tenant_id == Lot.tenant_id) & (Location.id == Lot.location_id)
        )
        .where(Booking.line_id.in_(line_ids))
        .order_by(*USED_FIRST)
        .execution_options(populate_existing=True)
    )
    kept: dict[uuid.UUID, list[Kept]] = {}
    missing: dict[uuid.UUID, Decimal] = {}
    for booking, lot_code, place, expected_on, cost in (await db.execute(statement)).all():
        if booking.lot_id is None:
            missing[booking.line_id] = booking.quantity
        else:
            kept.setdefault(booking.line_id, []).append(
                Kept(booking, lot_code, place, expected_on, cost)
            )
    return {
        line_id: Goods(kept.get(line_id, []), missing.get(line_id, Decimal(0)))
        for line_id in kept.keys() | missing.keys()
    }


async def of_lot(db: AsyncSession, lot_id: uuid.UUID) -> Sequence[Booking]:
    return await _rows(db, Booking.lot_id == lot_id)


async def booked_on(db: AsyncSession, lot_id: uuid.UUID) -> Decimal:
    booked = func.coalesce(func.sum(Booking.quantity), 0)
    return (await db.execute(select(booked).where(Booking.lot_id == lot_id))).scalar_one()


async def on_lots(db: AsyncSession, lot_ids: Collection[uuid.UUID]) -> Sequence[Booking]:
    """The least urgent first: those give way when goods are not there (BR-INV-016)."""
    return list(reversed(await _rows(db, Booking.lot_id.in_(lot_ids))))


async def waiting(db: AsyncSession, item_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """The orders with gaps for these items."""
    gaps = (Booking.item_id.in_(item_ids), Booking.lot_id.is_(None))
    return {one.order_id for one in await _rows(db, *gaps)}


async def gaps(
    db: AsyncSession, item_ids: Collection[uuid.UUID] | None = None
) -> list[tuple[Booking, Item, str]]:
    """What orders wait for, with the item and its unit; the most urgent first. Of all items, or
    of some."""
    statement = (
        select(Booking, Item, Unit.name)
        .join(Item, (Item.tenant_id == Booking.tenant_id) & (Item.id == Booking.item_id))
        .join(Unit, (Unit.tenant_id == Item.tenant_id) & (Unit.id == Item.unit_id))
        .where(Booking.lot_id.is_(None))
        .order_by(*_URGENT)
        .execution_options(populate_existing=True)
    )
    if item_ids is not None:
        statement = statement.where(Booking.item_id.in_(item_ids))
    return [(gap, item, unit) for gap, item, unit in (await db.execute(statement)).all()]


async def items_of_gaps(db: AsyncSession, ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    return {one.item_id for one in await _rows(db, Booking.id.in_(ids))}


async def orders_for(db: AsyncSession, item_id: uuid.UUID) -> list[str]:
    """The numbers of the orders that have or want goods of an item."""
    ids = {one.order_id for one in await _rows(db, Booking.item_id == item_id)}
    return sorted((await names_of(db, ids)).values())


async def free(db: AsyncSession, item_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    """What nobody has booked, there or coming."""
    return {
        item_id: sum((left for _, left in await _free(db, item_id)), Decimal(0))
        for item_id in item_ids
    }


async def _free(db: AsyncSession, item_id: uuid.UUID) -> list[tuple[uuid.UUID, Decimal]]:
    """(lot, free quantity) in the order in which they are used (BR-INV-006)."""
    booked = (
        select(func.coalesce(func.sum(Booking.quantity), 0))
        .where(Booking.tenant_id == Lot.tenant_id, Booking.lot_id == Lot.id)
        .correlate(Lot)
        .scalar_subquery()
    )
    free = LEFT - booked
    statement = select(Lot.id, free).where(Lot.item_id == item_id, free > 0).order_by(*USED_FIRST)
    return [(lot_id, left) for lot_id, left in (await db.execute(statement)).all()]


# ---- writing


async def _add(db: AsyncSession, need: Need, lot_id: uuid.UUID | None, quantity: Decimal) -> None:
    """To what the line has of the lot already, or to its gap."""
    same = Booking.lot_id.is_(None) if lot_id is None else Booking.lot_id == lot_id
    if present := await _rows(db, Booking.line_id == need.line_id, same):
        present[0].quantity += quantity
    else:
        first = select(func.min(Booking.asked_at)).where(Booking.line_id == need.line_id)
        asked_at = need.asked_at or (await db.execute(first)).scalar_one() or utcnow()
        db.add(
            Booking(
                item_id=need.item_id,
                lot_id=lot_id,
                order_kind=need.order_kind,
                order_id=need.order_id,
                line_id=need.line_id,
                needed_on=need.needed_on,
                asked_at=asked_at,  # nobody loses the place in the queue
                quantity=quantity,
            )
        )
    await db.flush()


def _need_of(one: Booking) -> Need:
    return Need(one.order_id, one.line_id, one.item_id, one.needed_on, one.asked_at, one.order_kind)


async def keep(db: AsyncSession, need: Need, lot_id: uuid.UUID, quantity: Decimal) -> None:
    """So many of this lot, which has that much free."""
    await _add(db, need, lot_id, quantity)


async def _less(db: AsyncSession, booking: Booking, quantity: Decimal) -> None:
    booking.quantity -= quantity
    if booking.quantity <= 0:
        await db.delete(booking)
    await db.flush()


async def _give(db: AsyncSession, need: Need, quantity: Decimal) -> Decimal:
    """Free goods, the oldest first (BR-INV-010); what is missing then."""
    for lot_id, free in await _free(db, need.item_id):
        if quantity <= 0:
            break
        part = min(quantity, free)
        await _add(db, need, lot_id, part)
        quantity -= part
    return quantity


async def _set_gap(db: AsyncSession, need: Need, quantity: Decimal) -> None:
    gap = await _rows(db, Booking.line_id == need.line_id, Booking.lot_id.is_(None))
    if gap:
        await _less(db, gap[0], gap[0].quantity - quantity)
    elif quantity > 0:
        await _add(db, need, None, quantity)


async def want(db: AsyncSession, need: Need, quantity: Decimal) -> None:
    """The line needs so many in all: keeps goods for it, and a gap for the rest."""
    goods = (await of_lines(db, {need.line_id})).get(need.line_id, NOTHING)
    over = goods.booked - quantity
    for one in reversed(goods.kept):  # the newest goods go first
        if over <= 0:
            break
        part = min(over, one.booking.quantity)
        await _less(db, one.booking, part)
        over -= part
    rest = max(quantity - goods.booked, Decimal(0))
    if quantity >= goods.booked + goods.missing:  # who needs less takes nothing more
        rest = await _give(db, need, rest)
    await _set_gap(db, need, rest)


async def choose(
    db: AsyncSession, need: Need, lot_id: uuid.UUID, quantity: Decimal, ordered: Decimal
) -> None:
    """So many of this lot (BR-INV-007), for a line of which `ordered` are ordered."""
    found = select(Lot).where(Lot.id == lot_id, Lot.item_id == need.item_id)
    lot = (await db.execute(found)).scalar_one_or_none()
    if lot is None:
        raise wrong("lot_id")
    check_free(lot, await booked_on(db, lot_id), quantity)
    goods = (await of_lines(db, {need.line_id})).get(need.line_id, NOTHING)
    open_ = ordered - goods.booked
    if quantity > open_:
        details = {"open": plain(max(open_, Decimal(0)))}
        raise AppError(409, "more_than_ordered", "error.more_than_ordered", ["quantity"], details)
    await _add(db, need, lot_id, quantity)
    await _set_gap(db, need, min(goods.missing, open_ - quantity))


def check_left(lot: Lot, quantity: Decimal) -> None:
    if quantity > lot.remaining:
        details = {"left": plain(lot.remaining)}
        raise AppError(409, "insufficient_stock", "error.insufficient_stock", ["quantity"], details)


def check_free(lot: Lot, booked: Decimal, quantity: Decimal) -> None:
    """To take out of the lot, or to book."""
    if lot.expected_quantity is None:
        check_left(lot, quantity)
    if quantity > lot.left - booked:
        details = {"free": plain(lot.left - booked)}
        raise AppError(409, "not_free", "error.not_free", ["quantity"], details)


async def release(db: AsyncSession, line_ids: Collection[uuid.UUID]) -> None:
    if line_ids:
        await db.execute(delete(Booking).where(Booking.line_id.in_(line_ids)))


async def release_one(
    db: AsyncSession, line_ids: Collection[uuid.UUID], booking_id: uuid.UUID
) -> bool:
    found = await _rows(db, Booking.id == booking_id, Booking.line_id.in_(line_ids))
    for booking in found:
        await _less(db, booking, booking.quantity)
    return bool(found)


async def needed_on(db: AsyncSession, line_id: uuid.UUID, day: date | None) -> None:
    await db.execute(update(Booking).where(Booking.line_id == line_id).values(needed_on=day))


async def serve(db: AsyncSession, item_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """Gives what is free to the gaps, the most urgent first (BR-INV-011). The orders that got
    something."""
    await db.flush()
    served: set[uuid.UUID] = set()
    for item_id in sorted(item_ids):
        for gap in await _rows(db, Booking.item_id == item_id, Booking.lot_id.is_(None)):
            need = _need_of(gap)
            missing = await _give(db, need, gap.quantity)
            if missing == gap.quantity:
                break  # nothing is free any more
            await _less(db, gap, gap.quantity - missing)
            served.add(need.order_id)
    return served


async def give_way(db: AsyncSession, booking: Booking, quantity: Decimal) -> None:
    """Its goods are not there: this much of it becomes a gap."""
    need = _need_of(booking)
    await _less(db, booking, quantity)
    await _add(db, need, None, quantity)


async def move_along(db: AsyncSession, lot: Lot, part: Lot, quantity: Decimal) -> None:
    """`quantity` of what is booked on the lot has become a part of its own; the most urgent
    bookings go along."""
    for booking in await of_lot(db, lot.id):
        if quantity <= 0:
            break
        moved = min(quantity, booking.quantity)
        db.add(
            Booking(
                item_id=booking.item_id,
                lot_id=part.id,
                order_kind=booking.order_kind,
                order_id=booking.order_id,
                line_id=booking.line_id,
                needed_on=booking.needed_on,
                asked_at=booking.asked_at,
                quantity=moved,
            )
        )
        await _less(db, booking, moved)
        quantity -= moved


def held() -> Subquery:
    """For the nightly check, to be joined: what is booked for each line, with its gap (`wanted`),
    without it (`booked`), and of goods that are there already (`there`)."""
    of_lot = Booking.lot_id.is_not(None)
    there = of_lot & Lot.expected_quantity.is_(None)

    def total(*conditions: ColumnElement[bool]) -> ColumnElement[Decimal]:
        return func.coalesce(func.sum(Booking.quantity).filter(*conditions), 0)

    return (
        select(
            Booking.order_kind,
            Booking.order_id,
            Booking.line_id,
            Booking.item_id,
            func.sum(Booking.quantity).label("wanted"),
            total(of_lot).label("booked"),
            total(there).label("there"),
        )
        .outerjoin(Lot, Lot.id == Booking.lot_id)
        .group_by(Booking.order_kind, Booking.order_id, Booking.line_id, Booking.item_id)
        .subquery("held")
    )
