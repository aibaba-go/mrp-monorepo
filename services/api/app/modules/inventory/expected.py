"""Goods that are on their way (FR-PUR-03, 05, 06). They are lots of which nothing is there: the
quantity is 0, so they are neither on hand nor in the ledger, and `expected_quantity` says how
much is coming. Orders can book them. When they arrive the same lot, or a part of it, is stock.

Whoever calls anything here holds the locks of the items, and calls `settle` in the end."""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from sqlalchemy import Subquery, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.domain import inventory as rules
from app.modules.inventory import bookings, repository
from app.modules.inventory.ledger import Reason, hold_place, note
from app.modules.inventory.models import Lot

type Source = Literal["purchase", "production"]  # also the reason in the ledger


@dataclass(frozen=True)
class Coming:
    quantity: Decimal  # in stock units
    unit_cost: Decimal
    expected_on: date


@dataclass(frozen=True)
class Arrival:
    quantity: Decimal
    unit_cost: Decimal
    value: Decimal
    location_id: uuid.UUID
    received_at: datetime


async def _lot(db: AsyncSession, lot_id: uuid.UUID) -> Lot:
    [lot] = await repository.lots_to_change(db, Lot.id == lot_id)
    return lot


async def expect(
    db: AsyncSession,
    code: str,
    item_id: uuid.UUID,
    unit_id: uuid.UUID,
    coming: Coming,
    now: datetime,
    source: Source = "purchase",
) -> uuid.UUID:
    places = await repository.list_locations(db)
    if not places:  # somebody has deleted the last one
        raise AppError(409, "location_missing", "error.location_missing")
    first = places[0][0]  # until somebody says where it is
    lot = Lot(
        code=code,
        item_id=item_id,
        unit_id=unit_id,
        location_id=first.id,
        status="received",
        quantity=Decimal(0),
        quantity_consumed=Decimal(0),
        unit_cost=coming.unit_cost,
        remaining_value=Decimal(0),
        source=source,
        received_at=now,
        expected_quantity=coming.quantity,
        expected_on=coming.expected_on,
    )
    db.add(lot)
    await db.flush()
    return lot.id


async def change(db: AsyncSession, lot_id: uuid.UUID, coming: Coming) -> set[uuid.UUID]:
    """The orders that lose goods, as less is coming: the least urgent first."""
    lot = await _lot(db, lot_id)
    lot.expected_quantity, lot.unit_cost = coming.quantity, coming.unit_cost
    lot.expected_on = coming.expected_on
    await db.flush()
    return await _give_way(db, lot_id, coming.quantity)


async def _give_way(db: AsyncSession, lot_id: uuid.UUID, left: Decimal) -> set[uuid.UUID]:
    over = await bookings.booked_on(db, lot_id) - left
    orders: set[uuid.UUID] = set()
    for booking in await bookings.on_lots(db, {lot_id}):
        if over <= 0:
            break
        part = min(over, booking.quantity)
        orders.add(booking.order_id)
        await bookings.give_way(db, booking, part)
        over -= part
    return orders


async def forget(db: AsyncSession, lot_id: uuid.UUID) -> set[uuid.UUID]:
    """Nothing comes any more. The orders that lose goods."""
    orders = await _give_way(db, lot_id, Decimal(0))
    lot = await _lot(db, lot_id)
    lot.expected_quantity = lot.expected_on = None
    lot.status = "canceled"
    await db.flush()
    return orders


async def arrive(
    db: AsyncSession,
    lot_id: uuid.UUID,
    arrival: Arrival,
    document: tuple[str, uuid.UUID],
    part_code: str | None,
) -> uuid.UUID:
    """The lot that is there now. With `part_code` the rest of it is still coming, and what came
    is a lot of its own with the most urgent bookings (BR-PUR-005)."""
    lot = await _lot(db, lot_id)
    where = await hold_place(db, arrival.location_id)
    values = {
        "quantity": arrival.quantity,
        "unit_cost": arrival.unit_cost,
        "remaining_value": arrival.value,
        "location_id": where.id,
        "received_at": arrival.received_at,
    }
    if part_code is None:
        lot.expected_quantity = lot.expected_on = None
        for name, value in values.items():
            setattr(lot, name, value)
        there = lot
    else:
        assert lot.expected_quantity is not None
        booked = await bookings.booked_on(db, lot_id)
        there = Lot(
            code=part_code,
            item_id=lot.item_id,
            unit_id=lot.unit_id,
            status="received",
            quantity_consumed=Decimal(0),
            source=lot.source,
            **values,
        )
        db.add(there)
        await db.flush()
        await bookings.move_along(db, lot, there, min(arrival.quantity, booked))
        lot.expected_quantity -= arrival.quantity
    await db.flush()
    reason = Reason(lot.source, document)
    note(db, there, there.quantity, there.remaining_value, reason, at=there.received_at)
    return there.id


async def take_back(
    db: AsyncSession, lot_id: uuid.UUID, expected_on: date, document: tuple[str, uuid.UUID]
) -> None:
    """It has not arrived after all; its bookings stay."""
    lot = await _lot(db, lot_id)
    if lot.quantity_consumed or await repository.was_split(db, lot_id):
        raise AppError(409, "lot_in_use", "error.lot_in_use")
    note(db, lot, -lot.quantity, -lot.remaining_value, Reason(lot.source, document))
    lot.expected_quantity, lot.expected_on = lot.quantity, expected_on
    lot.quantity = lot.remaining_value = Decimal(0)
    await db.flush()


async def revalue(db: AsyncSession, lot_id: uuid.UUID, unit_cost: Decimal) -> None:
    """It has cost something else than was thought: counts for what is still there, also for parts
    that were moved elsewhere, unless somebody has given them another cost."""
    before = (await _lot(db, lot_id)).unit_cost
    for lot in await repository.lot_with_parts(db, lot_id):
        if lot.unit_cost != before:
            continue
        lot.unit_cost = unit_cost
        value = rules.value_of(lot.remaining, unit_cost)
        if more := value - lot.remaining_value:
            lot.remaining_value = value
            note(db, lot, Decimal(0), more, Reason("revaluation"))
    await db.flush()


async def booked_for(db: AsyncSession, lot_ids: Collection[uuid.UUID]) -> list[str]:
    """The numbers of the orders that count on these goods."""
    ids = {one.order_id for one in await bookings.on_lots(db, lot_ids)}
    return sorted((await bookings.names_of(db, ids)).values())


async def settle(
    db: AsyncSession, item_ids: Collection[uuid.UUID], orders: Collection[uuid.UUID]
) -> None:
    """What is free goes to who waits; `orders` have lost or got something already."""
    lots = select(Lot.id).where(Lot.item_id.in_(item_ids))
    kept = {one.order_id for one in await bookings.on_lots(db, set((await db.scalars(lots)).all()))}
    served = await bookings.serve(db, item_ids)
    await bookings.tell(db, served | set(orders) | kept)


def lots() -> Subquery:
    """For the nightly check, to be joined: what each lot says about goods that are coming."""
    columns = (
        *(Lot.id, Lot.code, Lot.status, Lot.source),
        *(Lot.expected_quantity, Lot.expected_on),
    )
    return select(*columns).subquery("lots")
