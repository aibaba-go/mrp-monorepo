"""Locations, lots, write-offs and counting (FR-INV).

Every use case that changes stock first takes the lock of the item (`lock_items`), then those of
its lots, so that two of them never wait for each other (A-01). `_note` writes the ledger; nothing
else may change `quantity`, `quantity_consumed`, `remaining_value` or `location_id` of a lot.
"""

import uuid
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.access import Access, not_found
from app.core.action_log import Changes, changed, record
from app.core.actor import actor_var
from app.core.clock import ZONE, local_today, utcnow
from app.core.db import broken_constraint
from app.core.errors import AppError, in_use, uses_deleted, wrong
from app.core.fields import plain
from app.core.lists import ListQuery
from app.core.numbers import take_number
from app.core.once import Submission, earlier_result, remember
from app.core.versions import check_version
from app.domain import inventory as rules
from app.modules.inventory import bookings, repository
from app.modules.inventory.models import REMAINING, Location, Lot, StockMove, WriteOff
from app.modules.items import service as items

__all__ = ["bookings"]  # other modules reach them from here
type Database = async_sessionmaker[AsyncSession]

FIRST_LOCATION = "MAIN"
_MOST_COST = Decimal(10) ** 12  # what fits into the table

# What buying or making one would cost, or None. Modules after this one know it, so `main.py`
# introduces them (DES-001 §3.2).
type CostOf = Callable[[AsyncSession, uuid.UUID, Decimal], Awaitable[Decimal | None]]
_estimates: list[CostOf] = []


def estimate_with(cost_of: CostOf) -> None:
    _estimates[:] = [cost_of]


async def set_up_company(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """What a new company starts with (AC-INV-34); `db` is the transaction that creates it."""
    await repository.add_first_location(db, tenant_id, FIRST_LOCATION)


def may_see_costs(actor: Access) -> bool:
    return "costs:read" in actor.permissions


def _check_costs(actor: Access, unit_cost: Decimal | None) -> None:
    if unit_cost is not None and "costs:update" not in actor.permissions:
        raise AppError(403, "forbidden", "error.forbidden")


# ---- locations


@dataclass(frozen=True)
class LocationView:
    location: Location
    lots: int  # with goods


async def list_locations(database: Database) -> list[LocationView]:
    async with database.begin() as db:
        return [LocationView(*row) for row in await repository.list_locations(db)]


def _number_taken(error: IntegrityError) -> Exception:
    if str(broken_constraint(error)).endswith("_tenant_id_code"):
        return AppError(409, "number_taken", "error.number_taken", ["code"])
    return error


def _conflict(error: IntegrityError) -> Exception:
    """Somebody typed the number that this one had taken automatically: again with another."""
    if str(broken_constraint(error)).endswith("_tenant_id_code"):
        return AppError(409, "conflict", "error.conflict")
    return error


async def create_location(
    database: Database, sent: Submission, code: str, notes: str | None
) -> LocationView:
    location = Location(code=code, notes=notes)
    try:
        async with database.begin() as db:
            if (earlier := await earlier_result(db, sent)) is not None:
                return LocationView(await _location(db, earlier), 0)
            db.add(location)
            await db.flush()
            await remember(db, sent, location.id)
            content = {"code": (None, code)} | ({"notes": (None, notes)} if notes else {})
            await record(db, "create", "location", location.id, code, content)
            return LocationView(location, 0)
    except IntegrityError as error:
        raise _number_taken(error) from None


async def _location(db: AsyncSession, location_id: uuid.UUID, *, lock: bool = False) -> Location:
    found = await repository.location_by_id(db, location_id, lock=lock)
    if found is None or found.deleted_at is not None:
        raise not_found()
    return found


async def _place(db: AsyncSession, location_id: uuid.UUID) -> Location:
    """Where goods are put: nobody deletes it until the end of the transaction."""
    found = await repository.location_by_id(db, location_id)
    if found is None:
        raise wrong("location_id")
    if found.deleted_at is not None:
        raise uses_deleted([found.code])
    return found


async def _place_again(db: AsyncSession, lot: Lot) -> None:
    """Goods come back into a lot that was empty: the place may have been deleted since. Then it is
    there again, or the one that has its number now takes them."""
    place = await repository.location_by_id(db, lot.location_id, lock=True)
    assert place is not None  # rows of locations stay
    if place.deleted_at is None:
        return
    if other := await repository.location_by_code(db, place.code, hold=True):
        lot.location_id = other.id
        return
    place.deleted_at = None
    await record(db, "restore", "location", place.id, place.code)


async def update_location(
    database: Database, location_id: uuid.UUID, version: int, values: Mapping[str, Any]
) -> LocationView:
    try:
        async with database.begin() as db:
            location = await _location(db, location_id, lock=True)
            await check_version(db, "location", location, version)
            before = {name: getattr(location, name) for name in values}
            for name, value in values.items():
                setattr(location, name, value)
            if differences := changed(before, values):
                await record(db, "update", "location", location.id, location.code, differences)
            there = await repository.lots_there(db, Lot.location_id == location_id)
            return LocationView(location, len(there))
    except IntegrityError as error:
        raise _number_taken(error) from None


async def delete_location(database: Database, location_id: uuid.UUID, version: int) -> None:
    async with database.begin() as db:
        # The row is locked: nobody puts something there meanwhile.
        location = await _location(db, location_id, lock=True)
        await check_version(db, "location", location, version)
        there = await repository.lots_there(db, Lot.location_id == location_id, limit=11)
        if there:
            raise in_use([lot.code for lot in there])
        location.deleted_at = func.now()
        await record(db, "delete", "location", location_id, location.code)


async def locations_called(db: AsyncSession, code: str) -> list[Location]:
    found = await repository.location_by_code(db, code)
    return [found] if found else []


# ---- the ledger


async def lock_items(db: AsyncSession, ids: Collection[uuid.UUID]) -> None:
    """Until the end of the transaction nobody else changes the stock of these items. All of them
    at once, as the order keeps two transactions from waiting for each other (A-01)."""
    for item_id in sorted(ids):
        key = func.hashtextextended(str(item_id), 0)
        await db.execute(select(func.pg_advisory_xact_lock(key)))


@dataclass(frozen=True)
class Reason:
    name: str
    document: tuple[str, uuid.UUID] | None = None


def _note(
    db: AsyncSession,
    lot: Lot,
    quantity: Decimal,
    value: Decimal,
    reason: Reason,
    *,
    at: datetime | None = None,
) -> None:
    kind, document_id = reason.document or (None, None)
    actor = actor_var.get()
    db.add(
        StockMove(
            lot_id=lot.id,
            item_id=lot.item_id,
            location_id=lot.location_id,
            moved_at=at or utcnow(),
            quantity=quantity,
            value=value,
            reason=reason.name,
            document_kind=kind,
            document_id=document_id,
            actor_kind=actor.kind,
            actor_name=actor.name,
        )
    )


def _consume(db: AsyncSession, lot: Lot, quantity: Decimal, value: Decimal, reason: Reason) -> None:
    """Out of the lot, which has that much; below 0: back into it."""
    lot.quantity_consumed += quantity
    lot.remaining_value -= value
    _note(db, lot, -quantity, -value, reason)


async def _new_lot(db: AsyncSession, reason: Reason, **values: Any) -> Lot:
    lot = Lot(status="received", quantity_consumed=Decimal(0), **values)
    db.add(lot)
    await db.flush()
    _note(db, lot, lot.quantity, lot.remaining_value, reason, at=lot.received_at)
    return lot


# ---- lots


@dataclass(frozen=True)
class LotView:
    lot: Lot
    item: items.Item
    unit_name: str
    location: Location
    split_from: str | None
    booked: Decimal

    @property
    def free(self) -> Decimal:
        return self.lot.remaining - self.booked


@dataclass(frozen=True)
class LotFilter:
    state: str = "there"  # or "used_up", "canceled"
    item_id: uuid.UUID | None = None
    location_id: uuid.UUID | None = None


async def list_lots(
    database: Database, actor: Access, query: ListQuery, wanted: LotFilter
) -> tuple[list[LotView], int, bool]:
    states: dict[str, list[ColumnElement[bool]]] = {
        "there": [REMAINING > 0],
        "used_up": [REMAINING == 0, Lot.status == "received"],
        "canceled": [Lot.status == "canceled"],
    }
    conditions = states[wanted.state]
    if wanted.item_id is not None:
        conditions.append(Lot.item_id == wanted.item_id)
    if wanted.location_id is not None:
        conditions.append(Lot.location_id == wanted.location_id)
    async with database.begin() as db:
        rows, total, more = await repository.list_lots(
            db, conditions, query, costs=may_see_costs(actor)
        )
    return [LotView(*row) for row in rows], total, more


async def get_lot(database: Database, lot_id: uuid.UUID) -> LotView:
    async with database.begin() as db:
        return await _view(db, lot_id)


async def lot_called(db: AsyncSession, code: str) -> Lot | None:
    return (await db.execute(select(Lot).where(Lot.code == code))).scalar_one_or_none()


async def lots_of_item(db: AsyncSession, item_id: uuid.UUID) -> list[str]:
    """What keeps an item from being deleted."""
    return [lot.code for lot in await repository.lots_there(db, Lot.item_id == item_id, limit=11)]


async def goods_of_item(db: AsyncSession, item_id: uuid.UUID) -> list[str]:
    """What keeps an item in stock: its lots, and the orders that wait for it."""
    lots = await lots_of_item(db, item_id)
    return lots or await bookings.orders_for(db, item_id)


async def _more(db: AsyncSession, item_id: uuid.UUID) -> None:
    """There are more free goods: orders that wait get them at once (BR-INV-011)."""
    await bookings.tell(db, await bookings.serve(db, {item_id}))


async def _view(db: AsyncSession, lot_id: uuid.UUID) -> LotView:
    row = await repository.lot_by_id(db, lot_id)
    if row is None:
        raise not_found()
    return LotView(*row)


async def lot_as_entered(db: AsyncSession, lot: Lot) -> Decimal:
    """Its first quantity: moving a part makes the lot itself smaller."""
    return await repository.entered_quantity(db, lot.id) or lot.quantity


async def bookings_of_lot(
    database: Database, lot_id: uuid.UUID
) -> list[tuple[bookings.Booking, str]]:
    """Each with the number of its order."""
    async with database.begin() as db:
        await _view(db, lot_id)
        found = await bookings.of_lot(db, lot_id)
        names = await bookings.names_of(db, {one.order_id for one in found})
    return [(one, names.get(one.order_id, "")) for one in found]


async def _to_change(db: AsyncSession, lot_id: uuid.UUID) -> LotView:
    """With the locks of its item and of itself, as it is after waiting for them."""
    await lock_items(db, {(await _view(db, lot_id)).item.id})
    await repository.lots_to_change(db, Lot.id == lot_id)
    return await _view(db, lot_id)


async def _stockable(db: AsyncSession, item_id: uuid.UUID) -> items.Item:
    """An item that can come into stock, and stays so until the end of the transaction."""
    item = (await items.hold_items(db, {item_id})).get(item_id)
    if item is None:
        raise wrong("item_id")
    if item.deleted_at is not None:
        raise uses_deleted([f"{item.code} {item.name}"])
    if item.state == "draft":
        raise wrong("item_id", "item_is_draft")
    if not item.is_stocked:
        raise wrong("item_id", "item_not_stocked")
    return item


async def _usual_cost(db: AsyncSession, item_id: uuid.UUID, quantity: Decimal) -> Decimal:
    """BR-CST-002: of what is there, or else of buying or making it; 0 when nobody knows."""
    on_hand, value = await repository.stock_of(db, item_id)
    if on_hand:
        return rules.average_cost(on_hand, value)
    for cost_of in _estimates:
        found = await cost_of(db, item_id, quantity)
        if found is not None and found < _MOST_COST:
            return found
    return Decimal(0)


def _arrival(day: date | None) -> datetime:
    """Goods of an earlier day count from its beginning."""
    today = local_today()
    if day is None or day == today:
        return utcnow()
    if day > today:
        raise wrong("received_on", "in_future")
    if day.year < 1900:  # a slip, like 0026
        raise wrong("received_on")
    return datetime.combine(day, time(), ZONE).astimezone(UTC)


def _content(lot: Lot, item: items.Item, location: Location) -> Changes:
    """A new lot as the action log shows it: the cost only as "changed" (BR-GEN-016)."""
    content: dict[str, tuple[Any, Any] | None] = {
        "item": (None, f"{item.code} {item.name}"),
        "quantity": (None, plain(lot.quantity)),
        "location": (None, location.code),
        "unit_cost": None,
    }
    return content | ({"notes": (None, lot.notes)} if lot.notes else {})


async def create_lot(
    database: Database, actor: Access, sent: Submission, values: Mapping[str, Any]
) -> LotView:
    _check_costs(actor, values.get("unit_cost"))
    received_at = _arrival(values.get("received_on"))
    code = values.get("code") or await take_number(database, "lot", repository.lot_has_code)
    try:
        async with database.begin() as db:
            if (earlier := await earlier_result(db, sent)) is not None:
                return await _view(db, earlier)
            await lock_items(db, {values["item_id"]})
            item = await _stockable(db, values["item_id"])
            location = await _place(db, values["location_id"])
            quantity, unit_cost = values["quantity"], values.get("unit_cost")
            if unit_cost is None:
                unit_cost = await _usual_cost(db, item.id, quantity)
            lot = await _new_lot(
                db,
                Reason("manual"),
                code=code,
                item_id=item.id,
                unit_id=item.unit_id,
                location_id=location.id,
                quantity=quantity,
                unit_cost=unit_cost,
                remaining_value=rules.value_of(quantity, unit_cost),
                source="manual",
                received_at=received_at,
                notes=values.get("notes"),
            )
            await remember(db, sent, lot.id)
            await record(db, "create", "lot", lot.id, code, _content(lot, item, location))
            await _more(db, item.id)
            return await _view(db, lot.id)
    except IntegrityError as error:
        raise _number_taken(error) from None


def _wrong_status() -> AppError:
    return AppError(409, "wrong_status", "error.wrong_status")


async def update_lot(
    database: Database, actor: Access, lot_id: uuid.UUID, version: int, values: Mapping[str, Any]
) -> LotView:
    """Notes, and a unit cost that was wrong: of what is still there, not of what has gone."""
    _check_costs(actor, values.get("unit_cost"))
    async with database.begin() as db:
        lot = (await _to_change(db, lot_id)).lot
        if lot.status == "canceled":
            raise _wrong_status()
        await check_version(db, "lot", lot, version)
        before = {name: getattr(lot, name) for name in values}
        for name, value in values.items():
            setattr(lot, name, value)
        differences = dict(changed(before, values))
        if "unit_cost" in differences:
            differences["unit_cost"] = None
            value = rules.value_of(lot.remaining, lot.unit_cost)
            if more := value - lot.remaining_value:
                lot.remaining_value = value
                _note(db, lot, Decimal(0), more, Reason("revaluation"))
        if differences:
            await record(db, "update", "lot", lot_id, lot.code, differences)
        return await _view(db, lot_id)


async def cancel_lot(database: Database, lot_id: uuid.UUID, version: int) -> LotView:
    """It was entered by mistake: nothing of it has been used or moved elsewhere in part. The part
    itself was never entered; goods leave it by a write-off."""
    async with database.begin() as db:
        lot = (await _to_change(db, lot_id)).lot
        if lot.status == "canceled":
            raise _wrong_status()
        await check_version(db, "lot", lot, version)
        part = lot.split_from_id is not None
        used = lot.quantity_consumed or await bookings.booked_on(db, lot_id)
        if part or used or await repository.was_split(db, lot_id):
            raise AppError(409, "lot_in_use", "error.lot_in_use")
        _note(db, lot, -lot.quantity, -lot.remaining_value, Reason("cancel"))
        lot.status, lot.remaining_value = "canceled", Decimal(0)
        await record(db, "status", "lot", lot_id, lot.code, {"status": ("received", "canceled")})
        return await _view(db, lot_id)


def _check_left(lot: Lot, quantity: Decimal) -> None:
    if quantity > lot.remaining:
        details = {"left": plain(lot.remaining)}
        raise AppError(409, "insufficient_stock", "error.insufficient_stock", ["quantity"], details)


async def move_lot(
    database: Database,
    sent: Submission,
    lot_id: uuid.UUID,
    quantity: Decimal,
    location_id: uuid.UUID,
) -> LotView:
    """All of it, or a part that becomes a lot of its own (BR-INV-009, 013); the lot that is at
    the new place then."""
    try:
        return await _move_lot(database, sent, lot_id, quantity, location_id)
    except IntegrityError as error:
        raise _conflict(error) from None


async def _move_lot(
    database: Database,
    sent: Submission,
    lot_id: uuid.UUID,
    quantity: Decimal,
    location_id: uuid.UUID,
) -> LotView:
    code = None
    if quantity < (await get_lot(database, lot_id)).lot.remaining:  # else no number is needed
        code = await take_number(database, "lot", repository.lot_has_code)
    async with database.begin() as db:
        if (earlier := await earlier_result(db, sent)) is not None:
            return await _view(db, earlier)
        view = await _to_change(db, lot_id)
        lot, before = view.lot, view.location
        _check_left(lot, quantity)
        place = await _place(db, location_id)
        if place.id == before.id:
            raise wrong("location_id", "same_location")
        reason = Reason("relocation")
        name = f"{lot.code} {view.item.name}"
        if quantity == lot.remaining:
            _note(db, lot, -quantity, -lot.remaining_value, reason)
            lot.location_id = place.id
            _note(db, lot, quantity, lot.remaining_value, reason)
            await remember(db, sent, lot_id)
            differences = {"location": (before.code, place.code)}
            await record(db, "update", "lot", lot_id, name, differences)
            return await _view(db, lot_id)
        if code is None:  # more has come back into the lot since
            raise AppError(409, "conflict", "error.conflict")
        value = rules.value_out(quantity, lot.remaining, lot.remaining_value, lot.unit_cost)
        had = lot.quantity
        along = quantity - view.free  # free goods go first (BR-INV-009)
        lot.quantity -= quantity
        lot.remaining_value -= value
        _note(db, lot, -quantity, -value, reason)
        part = Lot(
            status="received",
            quantity_consumed=Decimal(0),
            code=code,
            item_id=lot.item_id,
            unit_id=lot.unit_id,
            location_id=place.id,
            quantity=quantity,
            unit_cost=lot.unit_cost,
            remaining_value=value,
            source=lot.source,
            split_from_id=lot.id,
            received_at=lot.received_at,
            notes=lot.notes,
        )
        db.add(part)
        await db.flush()
        _note(db, part, quantity, value, reason)
        await bookings.move_along(db, lot, part, along)
        await remember(db, sent, part.id)
        shown = {"quantity": (plain(had), plain(lot.quantity)), "split_into": (None, code)}
        await record(db, "update", "lot", lot_id, name, shown)
        content = {**_content(part, view.item, place), "split_from": (None, lot.code)}
        await record(db, "create", "lot", part.id, code, content)
        return await _view(db, part.id)


# ---- write-offs


@dataclass(frozen=True)
class WriteOffView:
    write_off: WriteOff
    lot: Lot
    item: items.Item
    unit_name: str


async def list_write_offs(
    database: Database, query: ListQuery, *, kind: str | None = None, status: str | None = None
) -> tuple[list[WriteOffView], int, bool]:
    conditions: list[ColumnElement[bool]] = []
    if kind is not None:
        conditions.append(WriteOff.kind == kind)
    if status is not None:
        conditions.append(WriteOff.status == status)
    async with database.begin() as db:
        rows, total, more = await repository.list_write_offs(db, conditions, query)
    return [WriteOffView(*row) for row in rows], total, more


async def _write_off(db: AsyncSession, write_off_id: uuid.UUID) -> WriteOffView:
    row = await repository.write_off_by_id(db, write_off_id)
    if row is None:
        raise not_found()
    return WriteOffView(*row)


async def _add_write_off(
    db: AsyncSession, lot: Lot, code: str, quantity: Decimal, kind: str, note: str | None
) -> WriteOff:
    """The lot is locked and has that much."""
    value = rules.value_out(quantity, lot.remaining, lot.remaining_value, lot.unit_cost)
    made = WriteOff(
        code=code,
        lot_id=lot.id,
        quantity=quantity,
        unit_cost=lot.unit_cost,
        value=value,
        kind=kind,
        note=note,
        status="valid",
        written_off_at=utcnow(),
    )
    db.add(made)
    await db.flush()
    reason = "count" if kind == "count" else "write_off"
    _consume(db, lot, quantity, value, Reason(reason, ("write_off", made.id)))
    content: Changes = {
        "lot": (None, lot.code),
        "quantity": (None, plain(quantity)),
        "kind": (None, kind),
    } | ({"note": (None, note)} if note else {})
    await record(db, "create", "write_off", made.id, code, content)
    return made


async def create_write_off(
    database: Database,
    sent: Submission,
    lot_id: uuid.UUID,
    quantity: Decimal,
    kind: str,
    note: str | None,
) -> WriteOffView:
    if kind == "other" and not note:
        raise wrong("note", "reason_required")
    code = await take_number(database, "write_off", repository.write_off_has_code)
    async with database.begin() as db:
        if (earlier := await earlier_result(db, sent)) is not None:
            return await _write_off(db, earlier)
        view = await _to_change(db, lot_id)
        lot = view.lot
        bookings.check_free(lot, view.booked, quantity)
        made = await _add_write_off(db, lot, code, quantity, kind, note)
        await remember(db, sent, made.id)
        return await _write_off(db, made.id)


async def undo_write_off(database: Database, write_off_id: uuid.UUID) -> WriteOffView:
    try:
        return await _undo_write_off(database, write_off_id)
    except IntegrityError as error:  # somebody made a location with that number meanwhile
        raise _conflict(error) from None


async def _undo_write_off(database: Database, write_off_id: uuid.UUID) -> WriteOffView:
    async with database.begin() as db:
        await lock_items(db, {(await _write_off(db, write_off_id)).item.id})
        row = await repository.write_off_by_id(db, write_off_id, lock=True)
        if row is None or row[0].status == "canceled":
            raise _wrong_status()
        done = row[0]
        [lot] = await repository.lots_to_change(db, Lot.id == done.lot_id)
        await _stockable(db, lot.item_id)
        await _place_again(db, lot)
        value = done.value
        if lot.unit_cost != done.unit_cost:  # corrected since
            value = rules.value_of(done.quantity, lot.unit_cost)
        name = "count" if done.kind == "count" else "undo"
        reason = Reason(name, ("write_off", done.id))
        _consume(db, lot, -done.quantity, -value, reason)
        done.status = "canceled"
        shown = {"status": ("valid", "canceled")}
        await record(db, "status", "write_off", done.id, done.code, shown)
        await _more(db, lot.item_id)
        return await _write_off(db, write_off_id)


# ---- counting


async def _present(db: AsyncSession, item_id: uuid.UUID, location_id: uuid.UUID) -> Sequence[Lot]:
    here = (Lot.item_id == item_id, Lot.location_id == location_id)
    return await repository.lots_there(db, *here)


@dataclass(frozen=True)
class Count:
    item_id: uuid.UUID
    location_id: uuid.UUID
    on_hand: Decimal  # as it was shown to the person who counted
    counted: Decimal
    unit_cost: Decimal | None = None  # of what was found
    note: str | None = None
    also_booked: bool = False  # orders may lose goods by it


async def set_counted_quantity(
    database: Database, actor: Access, sent: Submission, count: Count
) -> Decimal:
    """What is there now (BR-INV-016)."""
    _check_costs(actor, count.unit_cost)
    difference = count.counted - count.on_hand
    numbers: list[str] = []
    if difference > 0:
        numbers = [await take_number(database, "lot", repository.lot_has_code)]
    elif difference < 0:
        async with database.begin() as db:
            lots = await _present(db, count.item_id, count.location_id)
            losses = (await _losses(db, lots, -difference))[1]
        for _ in filter(None, losses):
            number = await take_number(database, "write_off", repository.write_off_has_code)
            numbers.append(number)
    try:
        async with database.begin() as db:
            if await earlier_result(db, sent) is None:
                await _settle(db, count, difference, numbers)
                await remember(db, sent, count.item_id)
            there = await _present(db, count.item_id, count.location_id)
            return sum((lot.remaining for lot in there), Decimal(0))
    except IntegrityError as error:
        raise _conflict(error) from None


async def _losses(
    db: AsyncSession, lots: Sequence[Lot], short: Decimal
) -> tuple[list[tuple[bookings.Booking, Decimal]], list[Decimal]]:
    """What each booking gives up, and what each lot loses, when so many are not there."""
    if short <= 0:
        return [], []
    places = {lot.id: place for place, lot in enumerate(lots)}
    kept = [(one, places[one.lot_id]) for one in await bookings.on_lots(db, places) if one.lot_id]
    booked = [Decimal(0)] * len(lots)
    for one, place in kept:
        booked[place] += one.quantity
    given, taken = rules.take_counted(
        short,
        [(lot.remaining, of) for lot, of in zip(lots, booked, strict=True)],
        [(place, one.quantity) for one, place in kept],
    )
    gives = [(one, much) for (one, _), much in zip(kept, given, strict=True) if much]
    return gives, taken


async def _settle(
    db: AsyncSession, count: Count, difference: Decimal, numbers: Sequence[str]
) -> None:
    await lock_items(db, {count.item_id})
    item = await _stockable(db, count.item_id)
    place = await _place(db, count.location_id)
    here = (Lot.item_id == item.id, Lot.location_id == place.id, REMAINING > 0)
    lots = await repository.lots_to_change(db, *here)
    on_hand = sum((lot.remaining for lot in lots), Decimal(0))
    if on_hand != count.on_hand:
        details = {"on_hand": plain(on_hand)}
        raise AppError(409, "stock_changed", "error.stock_changed", details=details)
    gives, losses = await _losses(db, lots, -difference)
    if gives and not count.also_booked:
        orders = await bookings.names_of(db, {one.order_id for one, _ in gives})
        details = {
            "booked": plain(sum((much for _, much in gives), Decimal(0))),
            "orders": ", ".join(sorted(orders.values())),
        }
        raise AppError(409, "stock_is_booked", "error.stock_is_booked", details=details)
    if sum(1 for part in losses if part) > len(numbers):  # booked in another way since
        raise AppError(409, "conflict", "error.conflict")
    for booking, much in gives:
        await bookings.give_way(db, booking, much)
    left = iter(numbers)
    for lot, part in zip(lots, losses, strict=False):
        if part:
            await _add_write_off(db, lot, next(left), part, "count", count.note)
    if gives:  # perhaps there is something elsewhere
        served = await bookings.serve(db, {item.id})
        await bookings.tell(db, served | {one.order_id for one, _ in gives})
    if difference <= 0:
        return
    unit_cost = count.unit_cost
    if unit_cost is None:
        newest = await repository.newest_lot(db, item.id)
        unit_cost = newest.unit_cost if newest else await _usual_cost(db, item.id, difference)
    lot = await _new_lot(
        db,
        Reason("count"),
        code=numbers[0],
        item_id=item.id,
        unit_id=item.unit_id,
        location_id=place.id,
        quantity=difference,
        unit_cost=unit_cost,
        remaining_value=rules.value_of(difference, unit_cost),
        source="count",
        received_at=utcnow(),
        notes=count.note,
    )
    await record(db, "create", "lot", lot.id, lot.code, _content(lot, item, place))
    await _more(db, item.id)
