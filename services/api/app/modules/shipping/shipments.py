"""Shipments (FR-SHP). One that was not sent only says what is to leave: the goods stay booked for
the order. Sending takes them out of the stock.

Locks: the goods of the items, the items, the order of the customer, then the shipment.
"""

import uuid
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import paper
from app.core.access import not_found
from app.core.action_log import changed, record
from app.core.clock import ZONE, local_today, moment_of, utcnow
from app.core.db import broken_constraint
from app.core.errors import AppError, in_use, wrong
from app.core.fields import plain
from app.core.lists import ListQuery
from app.core.numbers import take_number
from app.core.once import Submission, earlier_result, remember
from app.core.versions import check_version
from app.integrations import pdf
from app.modules.crm import service as crm
from app.modules.crm.service import Customer, CustomerOrder
from app.modules.inventory import service as inventory
from app.modules.items import service as items
from app.modules.items.service import Item
from app.modules.settings import service as settings
from app.modules.shipping import repository
from app.modules.shipping.models import Shipment, ShipmentLine

type Database = async_sessionmaker[AsyncSession]
type Line = Mapping[str, Any]
KIND = "shipment"
MOST_LINES = 200
_NOTHING = Decimal(0)
_FIELDS = ("code", "status", "address", "tracking_no", "notes", "received_by", "delivery_note")
_ALWAYS = {"tracking_no", "notes"}  # may change after it has left


@dataclass(frozen=True)
class LineView:
    line: ShipmentLine
    item: Item | None
    unit_name: str
    lot: inventory.LotShown | None


@dataclass(frozen=True)
class ShipmentView:
    shipment: Shipment
    order: CustomerOrder
    customer: Customer
    lines: Sequence[LineView]


@dataclass(frozen=True)
class ShipmentFilter:
    status: str | None = None  # None: all but the canceled ones; "delivered": also signed for
    order_id: uuid.UUID | None = None


@dataclass(frozen=True)
class Shippable:
    """What can leave of one line of an order, of one lot (BR-SHP-001)."""

    order_line_id: uuid.UUID
    description: str
    item: Item | None
    unit_name: str
    lot_id: uuid.UUID | None
    lot: inventory.LotShown | None
    quantity: Decimal


@dataclass(frozen=True)
class ReadyOrder:
    order: CustomerOrder
    customer: Customer


def _wrong_status() -> AppError:
    return AppError(409, "wrong_status", "error.wrong_status")


def _label(shipment: Shipment, customer: Customer) -> str:
    return f"{shipment.code} {customer.name}"


async def names_of(db: AsyncSession, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    return await repository.codes(db, ids)


async def users_of_item(db: AsyncSession, item_id: uuid.UUID) -> list[str]:
    """Those that were not canceled; most of them are known by their orders already."""
    line = ShipmentLine.item_id == item_id
    return await repository.codes_with(db, line, Shipment.status != "canceled")


async def users_of_unit(db: AsyncSession, unit_id: uuid.UUID) -> tuple[list[str], list[str]]:
    """Also canceled ones, which still count in their units."""
    return await repository.codes_with(db, ShipmentLine.unit_id == unit_id), []


async def open_with_lines(db: AsyncSession, line_ids: Collection[uuid.UUID]) -> list[str]:
    """Those that were not sent yet and have one of these lines of an order."""
    mine = ShipmentLine.order_line_id.in_(line_ids)
    return await repository.codes_with(db, mine, Shipment.status == "new")


async def open_of_order(db: AsyncSession, order_id: uuid.UUID) -> list[str]:
    return await repository.open_of_order(db, order_id)


# Feedback comes later; it tells the numbers of what is about a shipment.
type About = Callable[[AsyncSession, uuid.UUID], Awaitable[list[str]]]
_about: list[About] = []


def ask_before_undoing(about: About) -> None:
    _about[:] = [about]


# ---- reading


async def list_page(
    database: Database, query: ListQuery, wanted: ShipmentFilter
) -> tuple[Sequence[repository.ShipmentRow], int, bool]:
    conditions: list[ColumnElement[bool]] = []
    match wanted.status:
        case None:
            conditions.append(Shipment.status != "canceled")
        case "delivered":
            conditions.append(Shipment.delivered_on.is_not(None))
        case "shipped":
            conditions += [Shipment.status == "shipped", Shipment.delivered_on.is_(None)]
        case status:
            conditions.append(Shipment.status == status)
    if wanted.order_id is not None:
        conditions.append(Shipment.order_id == wanted.order_id)
    async with database.begin() as db:
        return await repository.list_shipments(db, conditions, query)


async def get(database: Database, shipment_id: uuid.UUID) -> ShipmentView:
    async with database.begin() as db:
        return await _view(db, shipment_id)


async def _view(db: AsyncSession, shipment_id: uuid.UUID, *, lock: bool = False) -> ShipmentView:
    row = await repository.shipment_by_id(db, shipment_id, lock=lock)
    if row is None:
        raise not_found()
    shipment, order, customer = row
    rows = await repository.lines_of(db, shipment_id)
    lots = await inventory.lots_shown(db, {line.lot_id for line, _, _ in rows if line.lot_id})
    lines = [
        LineView(line, item, unit, lots.get(line.lot_id) if line.lot_id else None)
        for line, item, unit in rows
    ]
    # as somebody walks through the store; what is in no store comes last
    lines.sort(key=lambda one: (one.lot is None, one.lot.location_code if one.lot else ""))
    return ShipmentView(shipment, order, customer, lines)


async def ready(database: Database) -> list[ReadyOrder]:
    """Orders with goods that are there and in no shipment yet (FR-SHP-11)."""
    async with database.begin() as db:
        rows = await repository.orders_with_goods(db)
        held = await repository.held(db, {order.id for order, *_ in rows})
        lots = await inventory.lots_shown(db, {lot_id for _, lot_id in held if lot_id})
    in_shipments: dict[uuid.UUID, Decimal] = {}
    for (line_id, lot_id), quantity in held.items():
        if lot_id is not None and lots[lot_id].is_there:  # others may wait for what is coming
            in_shipments[line_id] = in_shipments.get(line_id, _NOTHING) + quantity
    found: dict[uuid.UUID, ReadyOrder] = {}
    for order, customer, line_id, there in rows:
        if there > in_shipments.get(line_id, _NOTHING):
            found.setdefault(order.id, ReadyOrder(order, customer))
    return list(found.values())


async def shippable(
    database: Database, order_id: uuid.UUID, but: uuid.UUID | None = None
) -> tuple[crm.OrderView, list[Shippable]]:
    """`but`: a shipment that is being changed."""
    async with database.begin() as db:
        view = await crm.to_ship(db, order_id)
        return view, await _shippable(db, view, but)


async def _shippable(
    db: AsyncSession, view: crm.OrderView, but: uuid.UUID | None = None
) -> list[Shippable]:
    if view.order.status != "confirmed":
        return []
    held = await repository.held(db, {view.order.id}, but)
    lots = await inventory.lots_shown(
        db, {k.booking.lot_id for one in view.lines for k in one.goods.kept if k.booking.lot_id}
    )
    found: list[Shippable] = []
    for one in view.lines:
        line = one.line
        kept = [(k.booking.lot_id, k.booking.quantity) for k in one.goods.kept]
        for lot_id, booked in kept if one.is_stocked else [(None, one.open)]:
            quantity = booked - held.get((line.id, lot_id), _NOTHING)
            if quantity > 0:
                lot = lots.get(lot_id) if lot_id else None
                found.append(
                    Shippable(
                        line.id, line.description, one.item, one.unit_name, lot_id, lot, quantity
                    )
                )
    return found


def _in_words(view: ShipmentView) -> dict[str, Any]:
    shipment = view.shipment
    state = {name: getattr(shipment, name) for name in _FIELDS}
    for name in ("ship_on", "delivered_on"):
        day = getattr(shipment, name)
        state[name] = day.isoformat() if day else None

    def words(one: LineView) -> str:
        lot = f" ({one.lot.code})" if one.lot else ""
        return f"{one.line.description}{lot}: {plain(one.line.quantity)} {one.unit_name}"

    return state | {
        "order": view.order.code,
        "customer": f"{view.customer.code} {view.customer.name}",
        "lines": "; ".join(words(one) for one in view.lines) or None,
    }


# ---- writing


def _refusal(error: IntegrityError) -> Exception:
    match broken_constraint(error):
        case "uq_shipment_tenant_id_code":
            return AppError(409, "number_taken", "error.number_taken", ["code"])
        case _:
            return error


async def _hold(db: AsyncSession, order_id: uuid.UUID) -> crm.OrderView:
    """Nobody changes the order or its goods until the end of the transaction, so two shipments
    never have the same."""
    used = {one.item.id for one in (await crm.to_ship(db, order_id)).lines if one.item}
    await inventory.lock_items(db, used)
    await items.hold_items(db, used)
    order = await crm.to_ship(db, order_id, lock=True)
    if not {one.item.id for one in order.lines if one.item} <= used:
        raise AppError(409, "conflict", "error.conflict")  # another item since
    return order


def _checked(lines: Sequence[Line], possible: Sequence[Shippable]) -> list[dict[str, Any]]:
    """As they are stored."""
    known = {(one.order_line_id, one.lot_id): one for one in possible}
    wanted = {(line["order_line_id"], line["lot_id"]) for line in lines}
    if not lines or len(wanted) < len(lines):
        raise wrong("lines")
    result: list[dict[str, Any]] = []
    for line in lines:
        found = known.get((line["order_line_id"], line["lot_id"]))
        if found is None or line["quantity"] > found.quantity:
            name = found.description if found else ""
            details = {"name": name, "most": plain(found.quantity if found else _NOTHING)}
            raise AppError(409, "more_than_booked", "error.more_than_booked", ["lines"], details)
        result.append(
            {
                "order_line_id": found.order_line_id,
                "description": found.description,
                "item_id": found.item.id if found.item else None,
                "lot_id": found.lot_id,
                "quantity": line["quantity"],
            }
        )
    return result


async def _save_lines(
    db: AsyncSession, shipment_id: uuid.UUID, order: crm.OrderView, lines: list[dict[str, Any]]
) -> None:
    units = {one.line.id: one.line.unit_id for one in order.lines}
    for line in lines:
        unit_id = units[line["order_line_id"]]
        db.add(ShipmentLine(shipment_id=shipment_id, unit_id=unit_id, **line))
    await db.flush()


async def create(
    database: Database,
    sent: Submission,
    order_id: uuid.UUID,
    lines: Sequence[Line],
    ship_on: date | None,
) -> ShipmentView:
    code = await take_number(database, KIND, repository.shipment_has_code)
    try:
        async with database.begin() as db:
            if (earlier := await earlier_result(db, sent)) is not None:
                return await _view(db, earlier)
            order = await _hold(db, order_id)
            if order.order.status != "confirmed":
                raise _wrong_status()
            checked = _checked(lines, await _shippable(db, order))
            shipment = Shipment(
                code=code,
                order_id=order_id,
                status="new",
                ship_on=ship_on,
                address=order.order.shipping_address,
            )
            db.add(shipment)
            await db.flush()
            await _save_lines(db, shipment.id, order, checked)
            await remember(db, sent, shipment.id)
            view = await _view(db, shipment.id)
            content = {k: (None, v) for k, v in _in_words(view).items() if v is not None}
            label = _label(shipment, view.customer)
            await record(db, "create", KIND, shipment.id, label, content)
            return view
    except IntegrityError as error:
        raise _refusal(error) from None


async def _open(
    db: AsyncSession, shipment_id: uuid.UUID, version: int, *statuses: str, goods: bool = False
) -> tuple[ShipmentView, crm.OrderView | None]:
    """Locked and in one of these states; `goods`: with those of its order."""
    order = None
    if goods:
        order = await _hold(db, (await _view(db, shipment_id)).order.id)
    view = await _view(db, shipment_id, lock=True)
    await check_version(db, KIND, view.shipment, version)
    if view.shipment.status not in statuses:
        raise _wrong_status()
    return view, order


async def _saved(db: AsyncSession, view: ShipmentView, before: Mapping[str, Any]) -> ShipmentView:
    await db.flush()
    after = await _view(db, view.shipment.id)
    if differences := changed(before, _in_words(after)):
        repository.touch(after.shipment)
        label = _label(after.shipment, after.customer)
        await record(db, "update", KIND, after.shipment.id, label, differences)
        await db.flush()
    return after


async def update(
    database: Database, shipment_id: uuid.UUID, version: int, values: dict[str, Any]
) -> ShipmentView:
    """`lines` are all of them. After it has left only what does not concern the goods."""
    lines: Sequence[Line] | None = values.pop("lines", None)
    statuses = ["new"]
    if lines is None and values.keys() <= _ALWAYS:
        statuses.append("shipped")
    try:
        async with database.begin() as db:
            view, order = await _open(db, shipment_id, version, *statuses, goods=lines is not None)
            before = _in_words(view)
            for name, value in values.items():
                setattr(view.shipment, name, value)
            if lines is not None:
                assert order is not None  # held with the goods
                checked = _checked(lines, await _shippable(db, order, shipment_id))
                for one in view.lines:
                    await db.delete(one.line)
                await db.flush()
                await _save_lines(db, shipment_id, order, checked)
            return await _saved(db, view, before)
    except IntegrityError as error:
        raise _refusal(error) from None


async def ship(
    database: Database, shipment_id: uuid.UUID, version: int, shipped_on: date | None
) -> ShipmentView:
    """All or nothing (BR-SHP-002)."""
    moment = moment_of(shipped_on, "shipped_on")
    async with database.begin() as db:
        view, order = await _open(db, shipment_id, version, "new", goods=True)
        assert order is not None
        shipment, before = view.shipment, _in_words(view)
        if order.order.status != "confirmed":
            raise _wrong_status()
        still = {one.line.id: one for one in order.lines}
        lacking: list[str] = []
        shipped: dict[uuid.UUID, Decimal] = {}
        for one in view.lines:
            line = one.line
            of = still.get(line.order_line_id) if line.order_line_id else None
            total = shipped.get(line.order_line_id or line.id, _NOTHING) + line.quantity
            fine = of is not None and total <= of.open and of.line.item_id == line.item_id
            if fine and line.lot_id is not None and line.order_line_id is not None:
                fine = await inventory.uses.take(
                    db,
                    line.order_line_id,
                    line.lot_id,
                    line.quantity,
                    (KIND, shipment.id, line.id),
                    moment,
                )
            elif fine and of is not None:
                fine = not of.is_stocked  # it may be kept in stock only since then
            if not fine:
                lacking.append(f"{line.description}" + (f" ({one.lot.code})" if one.lot else ""))
            elif line.order_line_id is not None:
                shipped[line.order_line_id] = total
        if lacking:
            details = {"names": ", ".join(lacking)}
            raise AppError(409, "goods_not_there", "error.goods_not_there", ["lines"], details)
        await crm.add_shipped(db, order.order.id, shipped)
        shipment.status, shipment.shipped_at = "shipped", moment
        shipment.document = await crm.sides_of(db, order)
        return await _saved(db, view, before)


async def undo(database: Database, shipment_id: uuid.UUID, version: int) -> ShipmentView:
    """It has not left after all: the goods are back in their lots, booked for the order."""
    async with database.begin() as db:
        view, order = await _open(db, shipment_id, version, "shipped", goods=True)
        assert order is not None
        shipment, before = view.shipment, _in_words(view)
        for about in _about:
            if names := await about(db, shipment_id):
                raise in_use(names)
        if shipment.delivered_on is not None:
            raise AppError(409, "shipment_delivered", "error.shipment_delivered")
        back: dict[uuid.UUID, Decimal] = {}
        needs: dict[uuid.UUID, inventory.bookings.Need] = {}
        for one in view.lines:
            line_id = one.line.order_line_id
            assert line_id is not None  # what has left stays in the order
            back[line_id] = back.get(line_id, _NOTHING) - one.line.quantity
            if one.line.lot_id is not None:
                if one.item is None or not one.item.is_stocked:
                    raise AppError(409, "item_not_stocked", "error.item_not_stocked", ["lines"])
                needs[one.line.id] = crm.need_of(order, line_id)
        await inventory.uses.give_back(db, needs.keys(), needs)
        await crm.add_shipped(db, order.order.id, back)
        shipment.status, shipment.shipped_at, shipment.document = "new", None, None
        return await _saved(db, view, before)


async def cancel(database: Database, shipment_id: uuid.UUID, version: int) -> ShipmentView:
    async with database.begin() as db:
        view, _ = await _open(db, shipment_id, version, "new")
        before = _in_words(view)
        view.shipment.status = "canceled"
        return await _saved(db, view, before)


async def sign(
    database: Database,
    shipment_id: uuid.UUID,
    version: int,
    delivered_on: date | None,
    received_by: str | None,
    note: str | None,
) -> ShipmentView:
    """The customer has got it; without a day: not after all (FR-SHP-12)."""
    async with database.begin() as db:
        if delivered_on is None:  # a closed order has nothing that is still on its way
            order = await crm.to_ship(db, (await _view(db, shipment_id)).order.id, lock=True)
            if order.order.closed_at is not None:
                raise AppError(409, "order_closed", "error.order_closed")
        view, _ = await _open(db, shipment_id, version, "shipped")
        shipment, before = view.shipment, _in_words(view)
        if delivered_on is not None:
            if delivered_on > local_today():
                raise wrong("delivered_on", "in_future")
            assert shipment.shipped_at is not None  # it has left
            if delivered_on < shipment.shipped_at.astimezone(ZONE).date():
                raise wrong("delivered_on", "before_shipped")
        shipment.delivered_on = delivered_on
        shipment.received_by = received_by if delivered_on else None
        shipment.delivery_note = note if delivered_on else None
        return await _saved(db, view, before)


# ---- on paper


async def document(database: Database, shipment_id: uuid.UUID) -> tuple[str, bytes]:
    """(name of the file, PDF) of the delivery note, which has no prices (FR-DOC-11)."""
    async with database.begin() as db:
        view = await _view(db, shipment_id)
        order = await crm.to_ship(db, view.order.id, also_deleted=True)
        sides = view.shipment.document or await crm.sides_of(db, order)
        logo = await settings.logo_of(db, sides["seller"])
    shipment, sold = view.shipment, order.order
    made_at = shipment.shipped_at or utcnow()
    content = paper.Content(
        kind="delivery_note",
        number=None,
        is_draft=shipment.status == "new",
        is_canceled=shipment.status == "canceled",
        language=sold.language,
        currency=sold.currency,
        tax_rate=_NOTHING,
        discount=_NOTHING,
        dated=made_at.astimezone(ZONE).date(),
        valid_until=None,
        order=sold.code,
        reference=sold.customer_reference,
        payment_days=None,
        payment_from=sold.payment_from,
        contact_name=sold.contact_name,
        ship_to=shipment.address,
        delivery=None,
        notes=shipment.notes,
        lines=[
            paper.Line(
                one.line.description,
                sides["units"].get(str(one.line.unit_id), one.unit_name),
                _NOTHING,
                [paper.Offer(one.line.quantity, None, None)],
                lot=one.lot.code if one.lot else None,
            )
            for one in view.lines
        ],
        sums=None,
    )
    made = await pdf.document(
        content,
        {**sides, "code": shipment.code, "manager": None},
        logo,
        title=f"{shipment.code} {sides['buyer']['name']}",
        made_at=made_at,
        identifier=shipment.id.hex,
    )
    return f"{paper.file_name(shipment.code, 'shipment')}.pdf", made
