"""Manufacturing orders (FR-MFG).

What is made is a lot that is expected until the order is finished; its parts are booked like
those of a customer order. Locks: the goods of all items, the items, this order, then the orders
of customers.
"""

import uuid
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.access import not_found
from app.core.action_log import Changes, changed, record
from app.core.clock import local_today, moment_of, utcnow
from app.core.db import broken_constraint
from app.core.errors import AppError, in_use, uses_deleted, wrong
from app.core.fields import plain
from app.core.lists import ListQuery
from app.core.numbers import take_number
from app.core.once import Submission, earlier_result, remember
from app.core.versions import check_version
from app.domain import costing, exact
from app.domain.recipes import part_quantity
from app.modules.identity import service as identity
from app.modules.inventory import service as inventory
from app.modules.items import service as items
from app.modules.items.service import Item
from app.modules.manufacturing import planning, repository
from app.modules.manufacturing.models import (
    ManufacturingOperation,
    ManufacturingOrder,
    ManufacturingPart,
)
from app.modules.manufacturing.planning import Plan
from app.modules.recipes import service as recipes

type Database = async_sessionmaker[AsyncSession]
bookings, expected, uses = inventory.bookings, inventory.expected, inventory.uses

KIND = "manufacturing_order"
MOST_PARTS = 200
_NOTHING = Decimal(0)
_FIELDS = ("code", "status", "quantity", "starts_on", "due_on", "notes", "made_quantity")


@dataclass(frozen=True)
class PartView:
    part: ManufacturingPart
    item: Item
    unit_name: str
    goods: inventory.bookings.Goods = bookings.NOTHING
    used: inventory.uses.Used = uses.NOTHING
    unit_cost: Decimal = _NOTHING  # of what is neither used nor booked
    is_done: bool = False  # its order

    @property
    def open(self) -> Decimal:
        """Still to be taken out of the stock."""
        return max(self.part.quantity - self.used.quantity, _NOTHING)

    @property
    def missing(self) -> Decimal:
        if self.is_done:  # the item may be kept in stock only since then
            return self.goods.missing
        return self.open - self.goods.booked if self.item.is_stocked else _NOTHING

    @property
    def cost(self) -> Decimal:
        """As far as it is known: what was used, what is booked, and a guess for the rest."""
        kept = [exact.multiply(k.booking.quantity, k.unit_cost) for k in self.goods.kept]
        rest = exact.multiply(self.open - self.goods.booked, self.unit_cost)
        return costing.total([self.used.value, *kept, rest])


@dataclass(frozen=True)
class OperationView:
    operation: ManufacturingOperation
    minutes: Decimal
    cost: Decimal


def parts_state(order: ManufacturingOrder, parts: Sequence[PartView]) -> str | None:
    """BR-MFG-017; None when nobody waits for parts any more."""
    if order.status == "canceled":
        return None
    stocked = [one for one in parts if one.item.is_stocked]
    if order.status == "done":
        return "owed" if any(one.goods.booked or one.goods.missing for one in parts) else None
    if any(one.missing > 0 for one in stocked):
        return "missing"
    last = [day for one in stocked if (day := one.goods.last_on)]
    first = [day for one in stocked if (day := one.goods.first_on)]
    if not last or not first:
        return "ready"
    late = max(last) > order.parts_on or min(first) < local_today()
    return "delayed" if late else "expected"


@dataclass(frozen=True)
class OrderView:
    order: ManufacturingOrder
    item: Item
    unit_name: str
    parts: Sequence[PartView]
    operations: Sequence[OperationView] = ()
    lot_code: str = ""
    bom_code: str | None = None
    manager_name: str | None = None
    parent_code: str | None = None
    children: Sequence[tuple[uuid.UUID, str]] = ()
    used: Sequence[tuple[Any, str]] = field(default_factory=list[tuple[Any, str]])

    @property
    def parts_state(self) -> str | None:
        return parts_state(self.order, self.parts)

    @property
    def materials(self) -> Decimal:
        return exact.rounded(costing.total([one.cost for one in self.parts]), 2)

    @property
    def operation_costs(self) -> Decimal:
        return exact.rounded(costing.total([one.cost for one in self.operations]), 2)

    @property
    def cost(self) -> Decimal:
        """Of a finished order as it was worked out then."""
        known = self.order.cost
        return known if known is not None else self.materials + self.operation_costs

    @property
    def per_piece(self) -> Decimal:
        quantity = self.order.made_quantity or self.order.quantity
        return exact.rounded(exact.divide(self.cost, quantity), 6)

    @property
    def is_overdue(self) -> bool:
        return self.order.status in ("new", "in_progress") and self.order.due_on < local_today()


@dataclass(frozen=True)
class ListedOrder:
    order: ManufacturingOrder
    item: Item
    unit_name: str
    manager_name: str | None
    parts_state: str | None

    @property
    def is_overdue(self) -> bool:
        return OrderView(self.order, self.item, self.unit_name, ()).is_overdue


@dataclass(frozen=True)
class OrderFilter:
    status: str | None = None  # None: all but the canceled ones
    manager_id: uuid.UUID | None = None
    item_id: uuid.UUID | None = None


def _wrong_status() -> AppError:
    return AppError(409, "wrong_status", "error.wrong_status")


def _label(order: ManufacturingOrder, item: Item) -> str:
    return f"{order.code} {item.name}"


# ---- who uses what


async def _users(db: AsyncSession, *conditions: ColumnElement[bool]) -> list[str]:
    return [_label(row[0], row[1]) for row in await repository.orders_where(db, *conditions)]


def _with_item(item_id: uuid.UUID) -> ColumnElement[bool]:
    part = repository.has_part(ManufacturingPart.item_id == item_id)
    return (ManufacturingOrder.item_id == item_id) | part


async def users_of_item(db: AsyncSession, item_id: uuid.UUID) -> list[str]:
    return await _users(db, ManufacturingOrder.status != "canceled", _with_item(item_id))


async def users_of_unit(db: AsyncSession, unit_id: uuid.UUID) -> tuple[list[str], list[str]]:
    part = repository.has_part(ManufacturingPart.unit_id == unit_id)
    return await _users(db, (ManufacturingOrder.unit_id == unit_id) | part), []


async def open_for_item(db: AsyncSession, item_id: uuid.UUID) -> list[str]:
    """Orders that count on whether the item is kept in stock."""
    return await _users(db, repository.OPEN, _with_item(item_id))


async def names_of(db: AsyncSession, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    return await repository.codes(db, ids)


async def made_with(
    db: AsyncSession, order_id: uuid.UUID
) -> tuple[ManufacturingOrder, str | None] | None:
    """An order, and the number of the BOM that it was made by."""
    row = await repository.order_by_id(db, order_id)
    if row is None:
        return None
    order = row[0]
    boms = await recipes.boms_in_use(db, {order.bom_id} if order.bom_id else set())
    return order, boms[order.bom_id].code if order.bom_id else None


async def follow_goods(db: AsyncSession, order_ids: Collection[uuid.UUID]) -> None:
    """Nothing to do: whether its parts are there is worked out when somebody looks."""


# ---- reading


async def _parts(
    db: AsyncSession, order_ids: Collection[uuid.UUID], *, costs: bool
) -> dict[uuid.UUID, list[PartView]]:
    rows = await repository.parts_of(db, order_ids)
    ids = {part.id for part, _, _ in rows}
    goods, used = await bookings.of_lines(db, ids), await uses.of_lines(db, ids)
    done = await repository.done_of(db, order_ids)
    found: dict[uuid.UUID, list[PartView]] = {}
    for part, item, unit_name in rows:
        view = PartView(
            part,
            item,
            unit_name,
            goods.get(part.id, bookings.NOTHING),
            used.get(part.id, uses.NOTHING),
            is_done=part.order_id in done,
        )
        unknown = view.open - view.goods.booked
        if costs and unknown > 0:
            cost = part.owed_cost
            if cost is None:
                cost = await inventory.usual_cost(db, item.id, unknown)
            view = replace(view, unit_cost=cost)
        found.setdefault(part.order_id, []).append(view)
    return found


async def list_page(
    database: Database, query: ListQuery, wanted: OrderFilter
) -> tuple[list[ListedOrder], int, bool]:
    order = ManufacturingOrder
    status = wanted.status
    conditions: list[ColumnElement[bool]] = [
        order.status == status if status else order.status != "canceled"
    ]
    if wanted.manager_id is not None:
        conditions.append(order.manager_id == wanted.manager_id)
    if wanted.item_id is not None:
        conditions.append(order.item_id == wanted.item_id)
    async with database.begin() as db:
        rows, total, more = await repository.list_orders(db, conditions, query)
        names = {member.id: member.name for member in await identity.member_names(db)}
        parts = await _parts(db, {one.id for one, _, _ in rows}, costs=False)
    listed = [
        ListedOrder(
            one,
            item,
            unit_name,
            names.get(one.manager_id or one.id),
            parts_state(one, parts.get(one.id, [])),
        )
        for one, item, unit_name in rows
    ]
    return listed, total, more


async def list_managers(database: Database) -> list[identity.MemberName]:
    async with database.begin() as db:
        return await identity.member_names(db)


async def get(database: Database, order_id: uuid.UUID) -> OrderView:
    async with database.begin() as db:
        return await _view(db, order_id, costs=True)


async def _view(
    db: AsyncSession, order_id: uuid.UUID, *, lock: bool = False, costs: bool = False
) -> OrderView:
    """`costs`: also what the parts that are missing may cost, which takes its time."""
    row = await repository.order_by_id(db, order_id, lock=lock)
    if row is None:
        raise not_found()
    order, item, unit_name = row
    parts = (await _parts(db, {order_id}, costs=costs)).get(order_id, [])
    operations = [
        OperationView(one, *costing.operation(_work(one), order.quantity))
        for one in await repository.operations_of(db, order_id)
    ]
    manager = await identity.member_name(db, order.manager_id) if order.manager_id else None
    boms = await recipes.boms_in_use(db, {order.bom_id}) if order.bom_id else {}
    parents = await repository.codes(db, {order.parent_id}) if order.parent_id else {}
    return OrderView(
        order,
        item,
        unit_name,
        parts,
        operations,
        lot_code=await inventory.lot_code(db, order.lot_id),
        bom_code=boms[order.bom_id].code if order.bom_id else None,
        manager_name=manager.name if manager else None,
        parent_code=parents.get(order.parent_id) if order.parent_id else None,
        children=await repository.children(db, order_id),
        used=await uses.lots_of_lines(db, {one.part.id for one in parts}),
    )


def _work(one: ManufacturingOperation) -> costing.Work:
    return costing.Work(
        waits=one.waits,
        setup_minutes=one.setup_minutes,
        cycle_minutes=one.cycle_minutes,
        capacity=one.capacity,
        fixed_cost=one.fixed_cost,
        variable_cost=one.variable_cost,
        hourly_rate=one.hourly_rate,
    )


def _in_words(view: OrderView) -> dict[str, Any]:
    order = view.order
    state = {name: getattr(order, name) for name in _FIELDS}
    for name, value in state.items():
        if isinstance(value, Decimal):
            state[name] = plain(value)
        elif isinstance(value, date):
            state[name] = value.isoformat()

    def words(one: PartView) -> str:
        used = f", ✓ {plain(one.used.quantity)}" if one.used.quantity else ""
        return f"{one.item.code} {one.item.name}: {plain(one.part.quantity)} {one.unit_name}{used}"

    def goods(one: PartView) -> str:
        return f"{one.item.name}: {plain(one.goods.booked)} / {plain(one.open)} {one.unit_name}"

    open_ = order.status in ("new", "in_progress")
    return state | {
        "product": f"{view.item.code} {view.item.name}",
        "bom": f"{view.bom_code} v{order.bom_revision}" if view.bom_code else None,
        "manager": view.manager_name,
        "parts": "; ".join(words(one) for one in view.parts) or None,
        "goods": "; ".join(goods(one) for one in view.parts if one.item.is_stocked and open_)
        or None,
    }


# ---- making them


async def _check_manager(
    db: AsyncSession, manager_id: uuid.UUID | None, before: uuid.UUID | None = None
) -> None:
    if manager_id is None or manager_id == before:
        return
    member = await identity.member_name(db, manager_id)
    if member is None or not member.active:
        raise wrong("manager_id")


def _need(order: ManufacturingOrder, part: ManufacturingPart) -> inventory.bookings.Need:
    return bookings.Need(order.id, part.id, part.item_id, order.parts_on, order_kind=KIND)


@dataclass(frozen=True)
class New:
    item_id: uuid.UUID
    quantity: Decimal
    due_on: date
    starts_on: date | None = None
    bom_id: uuid.UUID | None = None
    manager_id: uuid.UUID | None = None
    notes: str | None = None
    with_parts: bool = False


def _check_days(starts_on: date | None, due_on: date) -> None:
    if starts_on is not None and starts_on > due_on:
        raise wrong("starts_on", "after_due")


async def create(database: Database, sent: Submission, new: New) -> OrderView:
    """With its bookings, and with `with_parts` an order for each part that is missing and can be
    made, over all levels (FR-MFG-02, 03)."""
    _check_days(new.starts_on, new.due_on)
    guess = await planning.plan(
        database, new.item_id, new.quantity, new.bom_id, with_parts=new.with_parts
    )
    count = len(list(guess.all_()))
    codes = [await take_number(database, KIND, repository.order_has_code) for _ in range(count)]
    lots = [await take_number(database, "lot", inventory.lot_has_code) for _ in range(count)]
    try:
        async with database.begin() as db:
            if (earlier := await earlier_result(db, sent)) is not None:
                return await _view(db, earlier, costs=True)
            await inventory.lock_items(db, guess.item_ids)
            await items.hold_items(db, guess.item_ids)
            await _check_manager(db, new.manager_id)
            plan = await planning.make_plan(
                db, new.item_id, new.quantity, new.bom_id, with_parts=new.with_parts
            )
            if len(list(plan.all_())) > count or not plan.item_ids <= guess.item_ids:
                raise AppError(409, "conflict", "error.conflict")  # somebody was faster
            numbers = iter(zip(codes, lots, strict=True))
            order = await _make(db, plan, new, None, numbers)
            await expected.settle(db, plan.item_ids, ())
            await remember(db, sent, order.id)
            return await _view(db, order.id, costs=True)
    except IntegrityError as error:
        raise _refusal(error) from None


async def _make(
    db: AsyncSession,
    plan: Plan,
    new: New,
    parent: ManufacturingOrder | None,
    numbers: Iterator[tuple[str, str]],
) -> ManufacturingOrder:
    code, lot_code = next(numbers)
    due_on = parent.parts_on if parent else new.due_on
    coming = expected.Coming(plan.quantity, plan.per_piece, due_on)
    item = plan.item
    lot_id = await expected.expect(
        db, lot_code, item.id, item.unit_id, coming, utcnow(), "production"
    )
    order = ManufacturingOrder(
        code=code,
        item_id=item.id,
        unit_id=item.unit_id,
        quantity=plan.quantity,
        bom_id=plan.bom_id,
        bom_revision=plan.bom_revision,
        lot_id=lot_id,
        parent_id=parent.id if parent else None,
        status="new",
        starts_on=None if parent else new.starts_on,
        due_on=due_on,
        manager_id=new.manager_id,
        notes=None if parent else new.notes,
    )
    db.add(order)
    await db.flush()
    for place, one in enumerate(plan.operations):
        db.add(
            ManufacturingOperation(
                order_id=order.id,
                place=place,
                work_center_id=one.work_center_id,
                work_center_name=one.work_center_name,
                description=one.description,
                **vars(one.work),
            )
        )
    for place, planned in enumerate(plan.parts):
        part = ManufacturingPart(
            order_id=order.id,
            place=place,
            item_id=planned.item.id,
            unit_id=planned.item.unit_id,
            quantity=planned.quantity,
            per_piece=planned.per_piece,
            conversion=planned.conversion,
        )
        db.add(part)
        await db.flush()
        if planned.item.is_stocked:
            need = _need(order, part)
            await bookings.want(db, need, part.quantity)
            if planned.made:  # it is made for this order, whoever else waits for the same
                made = await _make(db, planned.made, new, order, numbers)
                await bookings.choose(db, need, made.lot_id, made.quantity, part.quantity)
    await db.flush()
    view = await _view(db, order.id)
    content = {k: (None, v) for k, v in _in_words(view).items() if v is not None}
    await record(db, "create", KIND, order.id, _label(order, item), content)
    return order


def _refusal(error: IntegrityError) -> Exception:
    match broken_constraint(error):
        case "uq_manufacturing_order_tenant_id_code":
            return AppError(409, "number_taken", "error.number_taken", ["code"])
        case "uq_lot_tenant_id_code":
            return AppError(409, "conflict", "error.conflict")
        case "fk_manufacturing_order_tenant_id_manager_id":  # removed in this moment
            return wrong("manager_id")
        case _:
            return error


# ---- changing them


def _items_of(view: OrderView) -> set[uuid.UUID]:
    return {view.item.id, *(one.item.id for one in view.parts)}


async def _open(
    db: AsyncSession,
    order_id: uuid.UUID,
    version: int,
    *statuses: str,
    also: Collection[uuid.UUID] = (),
) -> OrderView:
    """Locked after the goods of its items and of `also`, and in one of these states."""
    used = _items_of(await _view(db, order_id)) | set(also)
    await inventory.lock_items(db, used)
    held = await items.hold_items(db, used)
    if len(held) < len(used):
        raise wrong("parts")
    view = await _view(db, order_id, lock=True)
    if not _items_of(view) <= used:
        raise AppError(409, "conflict", "error.conflict")
    await check_version(db, KIND, view.order, version)
    if view.order.status not in statuses:
        raise _wrong_status()
    return view


async def _saved(
    db: AsyncSession, view: OrderView, before: Mapping[str, Any], *, touch: bool = True
) -> OrderView:
    await db.flush()
    after = await _view(db, view.order.id, costs=True)
    if differences := changed(before, _in_words(after)):
        if touch:
            repository.touch(after.order)
        label = _label(after.order, after.item)
        shown: Changes = dict(differences)
        await record(db, "update", KIND, after.order.id, label, shown)
        await db.flush()
    return after


async def _want_again(db: AsyncSession, view: OrderView, was: Mapping[uuid.UUID, Decimal]) -> None:
    """The bookings of parts whose quantity has changed. Parts that somebody has released wait
    for a decision. `was`: what each needed before."""
    for one in view.parts:
        if not one.item.is_stocked:
            continue
        wanted, before = one.goods.booked + one.goods.missing, was.get(one.part.id)
        released = wanted == 0 and before
        if before is None or (before != one.open and not released):
            await bookings.want(db, _need(view.order, one.part), one.open)


async def update(
    database: Database, order_id: uuid.UUID, version: int, values: dict[str, Any]
) -> OrderView:
    """`values` has only what changes; `parts` are all of them (FR-MFG-06, 07)."""
    parts: Sequence[Mapping[str, Any]] | None = values.pop("parts", None)
    try:
        async with database.begin() as db:
            also = {one["item_id"] for one in parts or ()}
            view = await _open(db, order_id, version, "new", "in_progress", also=also)
            order, before, touched = view.order, _in_words(view), _items_of(view) | also
            was = {one.part.id: one.open for one in view.parts}
            old_quantity = order.quantity
            if "manager_id" in values:
                await _check_manager(db, values["manager_id"], order.manager_id)
            for name, value in values.items():
                setattr(order, name, value)
            _check_days(order.starts_on, order.due_on)
            if parts is not None:
                await _save_parts(db, view, parts)
            elif order.status == "new" and order.quantity != old_quantity:
                for one in view.parts:
                    part = one.part
                    if part.per_piece is not None and part.conversion is not None:
                        needed = part_quantity(part.per_piece, order.quantity, part.conversion)
                        part.quantity = max(needed, one.used.quantity, Decimal("0.0001"))
            await db.flush()
            view = await _view(db, order_id)
            await _want_again(db, view, was)
            for one in view.parts:
                await bookings.needed_on(db, one.part.id, order.parts_on)
            view = await _view(db, order_id, costs=True)
            coming = expected.Coming(order.quantity, view.per_piece, order.due_on)
            losers = await expected.change(db, order.lot_id, coming)
            await expected.settle(db, touched, losers)
            return await _saved(db, view, before)
    except IntegrityError as error:
        raise _refusal(error) from None


async def _save_parts(
    db: AsyncSession, view: OrderView, parts: Sequence[Mapping[str, Any]]
) -> None:
    known = {one.part.id: one for one in view.parts}
    ids = [one["id"] for one in parts if one["id"] in known]
    if len(set(ids)) < len(ids):
        raise wrong("parts")
    held = await items.hold_items(db, {one["item_id"] for one in parts})
    if any(one["item_id"] == view.item.id for one in parts):
        raise wrong("parts")  # a product is no part of itself
    kept: set[uuid.UUID] = set()
    for place, one in enumerate(parts):
        present = known.get(one["id"])
        if present is not None and present.item.id == one["item_id"]:
            if one["quantity"] < present.used.quantity:
                raise AppError(409, "part_used", "error.part_used", ["parts"])
            kept.add(present.part.id)
            present.part.place = place
            if one["quantity"] != present.part.quantity:
                present.part.quantity = one["quantity"]
                present.part.per_piece = present.part.conversion = None
            continue
        item = held[one["item_id"]]
        if item.deleted_at is not None:
            raise uses_deleted([f"{item.code} {item.name}"])
        db.add(
            ManufacturingPart(
                order_id=view.order.id,
                place=place,
                item_id=item.id,
                unit_id=item.unit_id,
                quantity=one["quantity"],
            )
        )
    for part_id in known.keys() - kept:
        if known[part_id].used.quantity:
            raise AppError(409, "part_used", "error.part_used", ["parts"])
        await bookings.release(db, {part_id})
        await db.delete(known[part_id].part)


def _parts_of(view: OrderView, part_id: uuid.UUID | None) -> list[PartView]:
    found = [
        one
        for one in view.parts
        if (part_id is None and one.item.is_stocked) or one.part.id == part_id
    ]
    if part_id is not None and not (found and found[0].item.is_stocked):
        raise wrong("part_id")
    return found


async def _booked(db: AsyncSession, view: OrderView, before: Mapping[str, Any]) -> OrderView:
    await expected.settle(db, _items_of(view), ())
    return await _saved(db, view, before)


async def book(
    database: Database, order_id: uuid.UUID, version: int, part_id: uuid.UUID | None
) -> OrderView:
    """What there is, and a gap for the rest."""
    async with database.begin() as db:
        view = await _open(db, order_id, version, "new", "in_progress", "done")
        before = _in_words(view)
        for one in _parts_of(view, part_id):
            await bookings.want(db, _need(view.order, one.part), one.open)
        return await _booked(db, view, before)


async def book_lot(
    database: Database,
    order_id: uuid.UUID,
    version: int,
    part_id: uuid.UUID,
    lot_id: uuid.UUID,
    quantity: Decimal,
) -> OrderView:
    async with database.begin() as db:
        view = await _open(db, order_id, version, "new", "in_progress", "done")
        before = _in_words(view)
        [one] = _parts_of(view, part_id)
        await bookings.choose(db, _need(view.order, one.part), lot_id, quantity, one.open)
        return await _booked(db, view, before)


async def release(
    database: Database, order_id: uuid.UUID, version: int, part_id: uuid.UUID | None
) -> OrderView:
    async with database.begin() as db:
        view = await _open(db, order_id, version, "new", "in_progress")
        before = _in_words(view)
        await bookings.release(db, [one.part.id for one in _parts_of(view, part_id)])
        return await _booked(db, view, before)


# ---- making the product


def _begin(order: ManufacturingOrder, at: datetime | None = None) -> None:
    """`at`: when it is finished already on an earlier day."""
    if order.status == "new":
        order.status, order.started_at = "in_progress", at or utcnow()
    elif at is not None and order.started_at is not None:
        order.started_at = min(order.started_at, at)


async def start(database: Database, order_id: uuid.UUID, version: int) -> OrderView:
    async with database.begin() as db:
        view = await _open(db, order_id, version, "new")
        before = _in_words(view)
        _begin(view.order)
        return await _saved(db, view, before)


async def consume(
    database: Database, order_id: uuid.UUID, version: int, part_id: uuid.UUID | None
) -> OrderView:
    """Takes what is booked and there out of the stock, before the order is finished."""
    async with database.begin() as db:
        view = await _open(db, order_id, version, "new", "in_progress")
        before = _in_words(view)
        chosen = _parts_of(view, part_id)
        if not any(one.goods.there for one in chosen):
            raise AppError(409, "nothing_to_use", "error.nothing_to_use")
        await uses.consume(db, [one.part.id for one in chosen])
        _begin(view.order)
        return await _saved(db, view, before)


async def finish(
    database: Database,
    order_id: uuid.UUID,
    version: int,
    quantity: Decimal,
    location_id: uuid.UUID,
    finished_on: date | None,
) -> OrderView:
    """Uses the parts that are there; those that are not are owed (FR-MFG-09, 18)."""
    moment = moment_of(finished_on, "finished_on")
    async with database.begin() as db:
        view = await _open(db, order_id, version, "new", "in_progress")
        order, before = view.order, _in_words(view)
        for one in view.parts:  # also what somebody has released: it must have been used
            if one.item.is_stocked and one.open > one.goods.booked:
                await bookings.want(db, _need(order, one.part), one.open)
        await uses.consume(db, [one.part.id for one in view.parts], at=moment)
        for one in (await _parts(db, {order_id}, costs=False)).get(order_id, []):
            if one.open:
                cost = await inventory.usual_cost(db, one.item.id, one.open)
                one.part.owed_cost = cost
        await db.flush()
        losers: set[uuid.UUID] = set()
        if quantity < order.quantity:  # who counted on the others waits again
            coming = expected.Coming(quantity, _NOTHING, order.due_on)
            losers = await expected.change(db, order.lot_id, coming)
        _begin(order, moment)
        view = await _view(db, order_id, costs=True)
        cost = view.materials + view.operation_costs
        order.cost, order.made_quantity = cost, quantity
        order.finished_at, order.status = moment, "done"
        unit_cost = exact.rounded(exact.divide(cost, quantity), 6)
        arrival = expected.Arrival(quantity, unit_cost, cost, location_id, moment)
        await expected.arrive(db, order.lot_id, arrival, (KIND, order.id), None)
        await expected.settle(db, _items_of(view), losers)
        return await _saved(db, view, before)


async def catch_up(database: Database, order_id: uuid.UUID, version: int) -> OrderView:
    """Parts that were missing at the end have come: they are used now, and the product costs
    what they really cost (AC-MFG-08)."""
    async with database.begin() as db:
        view = await _open(db, order_id, version, "done")
        before = _in_words(view)
        if not any(one.goods.there for one in view.parts):
            raise AppError(409, "nothing_to_use", "error.nothing_to_use")
        await uses.consume(db, [one.part.id for one in view.parts])
        view = await _view(db, order_id, costs=True)
        order = view.order
        order.cost = cost = view.materials + view.operation_costs
        assert order.made_quantity is not None  # it is done
        await expected.revalue(
            db, order.lot_id, exact.rounded(exact.divide(cost, order.made_quantity), 6)
        )
        return await _saved(db, view, before)


def _check_goes_back(view: OrderView) -> None:
    """What was used can only go back to what is kept in stock."""
    for one in view.parts:
        if one.used.quantity and not one.item.is_stocked:
            raise AppError(409, "item_not_stocked", "error.item_not_stocked", ["parts"])


async def undo_finish(database: Database, order_id: uuid.UUID, version: int) -> OrderView:
    """It is not finished after all, while nobody has used the product (FR-MFG-10)."""
    async with database.begin() as db:
        view = await _open(db, order_id, version, "done")
        order, before = view.order, _in_words(view)
        _check_goes_back(view)
        await expected.take_back(db, order.lot_id, order.due_on, (KIND, order.id))
        needs = {one.part.id: _need(order, one.part) for one in view.parts}
        await uses.give_back(db, needs.keys(), needs)
        for one in view.parts:
            one.part.owed_cost = None
        order.status, order.cost = "in_progress", None
        order.made_quantity = order.finished_at = None
        await db.flush()
        view = await _view(db, order_id, costs=True)
        coming = expected.Coming(order.quantity, view.per_piece, order.due_on)
        losers = await expected.change(db, order.lot_id, coming)
        await expected.settle(db, _items_of(view), losers)
        return await _saved(db, view, before)


async def cancel(database: Database, order_id: uuid.UUID, version: int) -> OrderView:
    """What it has used goes back into stock (FR-MFG-11)."""
    async with database.begin() as db:
        view = await _open(db, order_id, version, "new", "in_progress")
        order, before = view.order, _in_words(view)
        _check_goes_back(view)
        if names := await expected.booked_for(db, {order.lot_id}):
            raise in_use(names)
        await expected.forget(db, order.lot_id)
        parts = [one.part.id for one in view.parts]
        await uses.give_back(db, parts)
        await bookings.release(db, parts)
        order.status = "canceled"
        await db.flush()
        await expected.settle(db, _items_of(view), ())
        return await _saved(db, view, before)
