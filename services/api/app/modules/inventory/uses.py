"""Goods that lines of orders take out of stock, and bring back (BR-INV-012). Whoever calls
anything here holds the locks of the items."""

import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Subquery, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain import inventory as rules
from app.modules.inventory import bookings, repository
from app.modules.inventory.ledger import Reason, place_again, take_out
from app.modules.inventory.models import Booking, Lot, LotUse


@dataclass(frozen=True)
class Used:
    quantity: Decimal
    value: Decimal


_REASONS = {"shipment": "shipment"}  # of others: "consumption"
NOTHING = Used(Decimal(0), Decimal(0))


async def of_lines(db: AsyncSession, line_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, Used]:
    statement = (
        select(LotUse.line_id, func.sum(LotUse.quantity), func.sum(LotUse.value))
        .where(LotUse.line_id.in_(line_ids))
        .group_by(LotUse.line_id)
    )
    return {line_id: Used(q, value) for line_id, q, value in (await db.execute(statement)).all()}


async def lots_of_lines(
    db: AsyncSession, line_ids: Collection[uuid.UUID]
) -> list[tuple[LotUse, str]]:
    """Each with the number of its lot."""
    statement = (
        select(LotUse, Lot.code)
        .join(Lot, (Lot.tenant_id == LotUse.tenant_id) & (Lot.id == LotUse.lot_id))
        .where(LotUse.line_id.in_(line_ids))
        .order_by(Lot.code, LotUse.id)
    )
    return [(use, code) for use, code in (await db.execute(statement)).all()]


async def _booked(db: AsyncSession, line_ids: Collection[uuid.UUID]) -> Sequence[Booking]:
    mine = (Booking.line_id.in_(line_ids), Booking.lot_id.is_not(None))
    statement = select(Booking).where(*mine).order_by(Booking.lot_id, Booking.id)
    fresh = statement.execution_options(populate_existing=True)
    return (await db.execute(fresh)).scalars().all()


async def consume(
    db: AsyncSession, line_ids: Collection[uuid.UUID], *, at: datetime | None = None
) -> None:
    """Takes everything out that is booked for these lines and is there; what is still coming
    stays booked. `at`: when that was, though never before the goods had come."""
    for booking in await _booked(db, line_ids):
        [lot] = await repository.lots_to_change(db, Lot.id == booking.lot_id)
        if lot.expected_quantity is not None:
            continue
        quantity = booking.quantity
        value = rules.value_out(quantity, lot.remaining, lot.remaining_value, lot.unit_cost)
        document = (booking.order_kind, booking.order_id)
        moment = max(at, lot.received_at) if at else None
        take_out(db, lot, quantity, value, Reason("consumption", document), at=moment)
        db.add(
            LotUse(
                lot_id=lot.id,
                order_kind=booking.order_kind,
                order_id=booking.order_id,
                line_id=booking.line_id,
                quantity=quantity,
                unit_cost=lot.unit_cost,
                value=value,
            )
        )
        await db.delete(booking)
    await db.flush()


async def take(
    db: AsyncSession,
    booked_line: uuid.UUID,
    lot_id: uuid.UUID,
    quantity: Decimal,
    of: tuple[str, uuid.UUID, uuid.UUID],
    at: datetime,
) -> bool:
    """So many of this lot, which are booked for `booked_line`, for a line of another document:
    `of` is its kind, the document and the line. False: they are not there, or not booked."""
    mine = (Booking.line_id == booked_line, Booking.lot_id == lot_id)
    fresh = select(Booking).where(*mine).execution_options(populate_existing=True)
    booking = (await db.execute(fresh)).scalar_one_or_none()
    [lot] = await repository.lots_to_change(db, Lot.id == lot_id)
    if booking is None or booking.quantity < quantity or lot.expected_quantity is not None:
        return False
    kind, document_id, line_id = of
    value = rules.value_out(quantity, lot.remaining, lot.remaining_value, lot.unit_cost)
    reason = Reason(_REASONS.get(kind, "consumption"), (kind, document_id))
    take_out(db, lot, quantity, value, reason, at=max(at, lot.received_at))
    db.add(
        LotUse(
            lot_id=lot_id,
            order_kind=kind,
            order_id=document_id,
            line_id=line_id,
            quantity=quantity,
            unit_cost=lot.unit_cost,
            value=value,
        )
    )
    booking.quantity -= quantity
    if not booking.quantity:
        await db.delete(booking)
    await db.flush()
    return True


async def give_back(
    db: AsyncSession,
    line_ids: Collection[uuid.UUID],
    needs: Mapping[uuid.UUID, bookings.Need] | None = None,
) -> None:
    """Everything that these lines have taken goes back into its lots; with `needs` it stays booked
    for them."""
    for use, _ in await lots_of_lines(db, line_ids):
        [lot] = await repository.lots_to_change(db, Lot.id == use.lot_id)
        await place_again(db, lot)
        value = use.value
        if lot.unit_cost != use.unit_cost:  # corrected since
            value = rules.value_of(use.quantity, lot.unit_cost)
        document = (use.order_kind, use.order_id)
        reason = Reason(_REASONS.get(use.order_kind, "consumption"), document)
        take_out(db, lot, -use.quantity, -value, reason)
        await db.flush()
        if needs is not None:
            await bookings.keep(db, needs[use.line_id], lot.id, use.quantity)
        await db.delete(use)
    await db.flush()


def totals() -> Subquery:
    """For the nightly check, to be joined: what each line has used."""
    return (
        select(LotUse.line_id, func.sum(LotUse.quantity).label("quantity"))
        .group_by(LotUse.line_id)
        .subquery("used")
    )
