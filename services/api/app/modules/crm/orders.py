"""Customer orders: what a customer has confirmed to want (FR-SAL).

Locks are taken in one order: customer, goods of the items, items, quotation, orders. A line gets
its BOM when the order is confirmed, and keeps that version while the BOM goes on changing. Goods
are booked in the inventory (`bookings`), and the status of a confirmed order follows them.
"""

import uuid
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import paper
from app.core.access import not_found
from app.core.action_log import Changes, changed, record
from app.core.clock import ZONE, local_today, utcnow
from app.core.db import broken_constraint
from app.core.errors import AppError, in_use, uses_deleted, wrong
from app.core.fields import plain
from app.core.lists import ListQuery
from app.core.numbers import take_number
from app.core.once import Submission, earlier_result, remember
from app.core.versions import check_version
from app.domain import sales
from app.integrations import pdf
from app.modules.crm import inquiries, quotations, repository
from app.modules.crm import order_repository as own
from app.modules.crm.managers import check_manager
from app.modules.crm.models import Customer, CustomerAddress, CustomerOrder, CustomerOrderLine
from app.modules.identity import service as identity
from app.modules.inventory import service as inventory
from app.modules.items import service as items
from app.modules.items.service import Item
from app.modules.recipes import service as recipes
from app.modules.settings import service as settings

type Database = async_sessionmaker[AsyncSession]
type Line = dict[str, Any]
bookings = inventory.bookings

# What an order says besides its lines.
_FIELDS = (
    "code",
    "status",
    "customer_reference",
    "contact_name",
    "currency",
    "language",
    "tax_rate",
    "discount",
    "deliver_on",
    "delivery_terms",
    "shipping_address",
    "payment_days",
    "payment_from",
    "notes",
    "internal_notes",
)
# What a copy takes over.
_TERMS = (
    "contact_name",
    "currency",
    "language",
    "tax_rate",
    "discount",
    "delivery_terms",
    "shipping_address",
    "payment_days",
    "payment_from",
    "notes",
    "internal_notes",
)
_LINE_FIELDS = (
    "item_id",
    "unit_id",
    "description",
    "quantity",
    "price",
    "discount",
    "deliver_on",
)
MOST_LINES = 100
_GOODS = ("preparing", "ready")  # states of a confirmed order that follow its goods


@dataclass(frozen=True)
class LineView:
    line: CustomerOrderLine
    item: Item | None
    unit_name: str
    bom: recipes.BomInUse | None = None
    goods: inventory.bookings.Goods = inventory.bookings.NOTHING
    needed_on: date | None = None

    @property
    def is_stocked(self) -> bool:
        return self.item is not None and self.item.is_stocked

    @property
    def open(self) -> Decimal:
        """Still to be shipped."""
        return self.line.quantity - self.line.shipped

    @property
    def state(self) -> str | None:
        """BR-SAL-007; None: nothing is booked for it."""
        if not self.is_stocked:
            return None
        if not self.open:
            return "shipped"
        if self.goods.there >= self.open:
            return "ready"
        if self.goods.booked < self.open:
            return "missing" if self.goods.missing else "not_booked"
        return self._in_time()

    def _in_time(self) -> str:
        """Of goods that are still coming; what is late may come today."""
        today, last = local_today(), self.goods.last_on
        if self.needed_on is None or last is None:
            return "expected"
        coming = max(last, today)
        if coming > self.needed_on:
            return "delayed"
        return "possibly_delayed" if coming == self.needed_on else "expected"


@dataclass(frozen=True)
class OrderView:
    order: CustomerOrder
    customer: Customer
    quotation_code: str | None
    manager_name: str | None
    lines: Sequence[LineView]

    def amount(self, line: CustomerOrderLine) -> Decimal | None:
        if line.price is None:
            return None
        decimals = sales.decimals_of(self.order.currency)
        return sales.line_sum(line.quantity, line.price, line.discount, decimals)

    @property
    def sums(self) -> sales.Sums | None:
        """None while a price is missing."""
        found = [self.amount(one.line) for one in self.lines]
        amounts = [amount for amount in found if amount is not None]
        if not found or len(amounts) < len(found):
            return None
        order = self.order
        decimals = sales.decimals_of(order.currency)
        return sales.document(amounts, order.discount, order.tax_rate, decimals)


@dataclass(frozen=True)
class ListedOrder:
    order: CustomerOrder
    customer: Customer
    manager_name: str | None
    stocked_lines: int
    booked_lines: int
    ready_lines: int


@dataclass(frozen=True)
class OrderFilter:
    status: str | None = None  # None: all but the canceled ones
    manager_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    quotation_id: uuid.UUID | None = None
    deleted: bool = False


def is_overdue(order: CustomerOrder) -> bool:
    day = order.deliver_on
    done = order.status == "canceled" or order.is_shipped
    return not done and day is not None and day < local_today()


def _label(order: CustomerOrder, customer: Customer) -> str:
    return f"{order.code} {customer.name}"


# ---- who uses what


async def _users(db: AsyncSession, *conditions: ColumnElement[bool]) -> list[str]:
    return [_label(order, customer) for order, customer in await own.orders_where(db, *conditions)]


async def users_of_customer(db: AsyncSession, customer_id: uuid.UUID) -> list[str]:
    return await _users(db, *own.ALIVE, CustomerOrder.customer_id == customer_id)


async def users_of_item(db: AsyncSession, item_id: uuid.UUID) -> list[str]:
    return await _users(db, *own.ALIVE, own.has_line(CustomerOrderLine.item_id == item_id))


async def users_of_unit(db: AsyncSession, unit_id: uuid.UUID) -> tuple[list[str], list[str]]:
    """(present, deleted) ones; a canceled order still counts in its units."""
    uses = own.has_line(CustomerOrderLine.unit_id == unit_id)
    return (
        await _users(db, uses, CustomerOrder.deleted_at.is_(None)),
        await _users(db, uses, CustomerOrder.deleted_at.is_not(None)),
    )


# ---- reading


async def list_page(
    database: Database, query: ListQuery, wanted: OrderFilter
) -> tuple[list[ListedOrder], int, bool]:
    conditions: list[ColumnElement[bool]] = [
        CustomerOrder.deleted_at.is_not(None)
        if wanted.deleted
        else CustomerOrder.deleted_at.is_(None),
        CustomerOrder.status
        == ("confirmed" if wanted.status in (*_GOODS, "shipped", "closed") else wanted.status)
        if wanted.status
        else CustomerOrder.status != "canceled",
    ]
    if wanted.status in ("confirmed", *_GOODS):
        conditions.append(CustomerOrder.goods_ready.is_(wanted.status == "ready"))
        conditions.append(CustomerOrder.goods_booked.is_(wanted.status != "confirmed"))
    if wanted.status in ("confirmed", "shipped", "closed", *_GOODS):
        conditions.append(CustomerOrder.is_shipped.is_(wanted.status in ("shipped", "closed")))
    if wanted.status in ("shipped", "closed"):
        closed = CustomerOrder.closed_at
        is_closed = wanted.status == "closed"
        conditions.append(closed.is_not(None) if is_closed else closed.is_(None))
    for column, value in (
        (CustomerOrder.manager_id, wanted.manager_id),
        (CustomerOrder.customer_id, wanted.customer_id),
        (CustomerOrder.quotation_id, wanted.quotation_id),
    ):
        if value is not None:
            conditions.append(column == value)
    async with database.begin() as db:
        rows, total, more = await own.list_orders(db, conditions, query)
        names = {member.id: member.name for member in await identity.member_names(db)}
        counts = await _counts(db, {o.id for o, _ in rows if o.status == "confirmed"})
    listed = [
        ListedOrder(o, c, names.get(o.manager_id or o.id), *counts.get(o.id, (0, 0, 0)))
        for o, c in rows
    ]
    return listed, total, more


async def get(database: Database, order_id: uuid.UUID) -> OrderView:
    async with database.begin() as db:
        return await _view(db, order_id)


async def _view(db: AsyncSession, order_id: uuid.UUID, *, lock: bool = False) -> OrderView:
    row = await own.order_by_id(db, order_id, lock=lock)
    if row is None:
        raise not_found()
    order, customer, quotation_code = row
    manager = await identity.member_name(db, order.manager_id) if order.manager_id else None
    rows = await own.lines_of(db, order_id)
    boms = await recipes.boms_in_use(db, {line.bom_id for line, _, _ in rows if line.bom_id})
    goods = await bookings.of_lines(db, {line.id for line, _, _ in rows})
    lines = [
        LineView(
            line,
            item,
            unit,
            boms.get(line.bom_id) if line.bom_id else None,
            goods.get(line.id, bookings.NOTHING),
            line.deliver_on or order.deliver_on,
        )
        for line, item, unit in rows
    ]
    return OrderView(order, customer, quotation_code, manager.name if manager else None, lines)


def _in_words(view: OrderView) -> dict[str, Any]:
    """An order as the action log shows it. `prices` tells only that they have changed: not
    everybody who sees orders may see them (BR-GEN-016)."""
    order = view.order
    state = {name: getattr(order, name) for name in _FIELDS}
    state["status"] = order.state
    state["deliver_on"] = order.deliver_on.isoformat() if order.deliver_on else None
    for name in ("tax_rate", "discount"):
        state[name] = plain(state[name])

    def words(one: LineView) -> str:
        line = one.line
        item = f" ({one.item.code})" if one.item else ""
        day = f", {line.deliver_on.isoformat()}" if line.deliver_on else ""
        bom = f", {one.bom.code} v{line.bom_revision}" if one.bom else ""
        discount = f", −{plain(line.discount)}%" if line.discount else ""
        amount = f"{plain(line.quantity)} {one.unit_name}"
        return f"{line.description}{item}: {amount}{discount}{day}{bom}"

    def price(one: LineView) -> str:
        return plain(one.line.price) if one.line.price is not None else "?"

    def goods(one: LineView) -> str:
        booked, wanted = plain(one.goods.booked), plain(one.open)
        return f"{one.line.description}: {booked} / {wanted} {one.unit_name}"

    kept = [goods(one) for one in view.lines if one.goods.kept or one.goods.missing]
    return state | {
        "goods": "; ".join(kept) or None,
        "customer": f"{view.customer.code} {view.customer.name}",
        "quotation": view.quotation_code,
        "manager": view.manager_name,
        "lines": "; ".join(words(one) for one in view.lines) or None,
        "shipped": "; ".join(
            f"{one.line.description}: {plain(one.line.shipped)} / {plain(one.line.quantity)}"
            for one in view.lines
            if one.line.shipped
        )
        or None,
        "prices": "; ".join(price(one) for one in view.lines) or None,
    }


def _hidden(changes: Changes) -> dict[str, tuple[Any, Any] | None]:
    return {name: None if name == "prices" else both for name, both in changes.items()}


# ---- lines


async def _settled(
    db: AsyncSession, lines: Sequence[Mapping[str, Any]], present: Sequence[CustomerOrderLine]
) -> list[Line]:
    """Checked and as they are stored."""
    ids = [line["id"] for line in lines if line["id"] is not None]
    if len(set(ids)) < len(ids):
        raise wrong("lines")
    held = await quotations.hold_items(db, [line["item_id"] for line in lines])
    before = {line.item_id for line in present}
    known = {line.id for line in present}
    settled: list[Line] = []
    for line in lines:
        item = held.get(line["item_id"])
        if item is not None and not item.is_sellable and item.id not in before:
            raise wrong("lines", "item_not_sellable")
        unit_id = item.unit_id if item else line["unit_id"]
        if unit_id is None:
            raise wrong("lines", "unknown_unit")
        # somebody may keep a line that somebody else has removed meanwhile
        line_id = line["id"] if line["id"] in known else None
        settled.append({**line, "id": line_id, "unit_id": unit_id})
    return settled


def _contents(lines: Sequence[Mapping[str, Any]]) -> list[list[Any]]:
    return [[line[name] for name in _LINE_FIELDS] for line in lines]


def _check_complete(view: OrderView) -> None:
    """What a confirmed order needs (AC-SAL-24)."""
    if not view.lines or any(one.line.price is None for one in view.lines):
        raise AppError(409, "prices_missing", "error.prices_missing", ["lines"])
    drafts = {f"{i.code} {i.name}" for one in view.lines if (i := one.item) and i.state == "draft"}
    if drafts:
        names = {"names": ", ".join(sorted(drafts))}
        raise AppError(409, "items_are_drafts", "error.items_are_drafts", ["lines"], names)


async def _fix_boms(db: AsyncSession, view: OrderView, *, renew: bool = False) -> None:
    """For lines without one: that of the quotation, or else the present one of the product.
    `renew`: the present one for all lines; one whose product has none now keeps what it has."""
    order = view.order
    made = [
        (one.line, one.item)
        for one in view.lines
        if one.item and one.item.source == "made" and (renew or one.line.bom_id is None)
    ]
    if not made:
        return
    offered: dict[uuid.UUID, tuple[uuid.UUID, int]] = {}
    if order.quotation_id and order.quotation_number and not renew:
        offered = await own.quoted_boms(db, order.quotation_id, order.quotation_number)
        # Somebody may have renewed this order: then the one of the quotation is over.
        for line in (one.line for one in view.lines if one.line.bom_id):
            if line.item_id and offered.get(line.item_id) != (line.bom_id, line.bom_revision):
                offered.pop(line.item_id, None)
    alive = await recipes.boms_in_use(db, {bom_id for bom_id, _ in offered.values()})
    first = await recipes.first_boms(db, {item.id for _, item in made})
    for line, item in made:
        found = offered.get(item.id)
        if found is None or alive[found[0]].deleted:
            found = first.get(item.id)
        if found is not None:
            line.bom_id, line.bom_revision = found


# ---- goods


async def _counts(
    db: AsyncSession, order_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, tuple[int, int, int]]:
    """Of each order: lines that need goods, those that have them booked, and those whose goods
    are there."""
    if not order_ids:
        return {}
    lines = await own.goods_of_orders(db, order_ids)
    goods = await bookings.of_lines(db, {line_id for _, line_id, _ in lines})
    counts: dict[uuid.UUID, tuple[int, int, int]] = {}
    for order_id, line_id, quantity in lines:
        stocked, booked, ready = counts.get(order_id, (0, 0, 0))
        has = goods.get(line_id, bookings.NOTHING)
        counts[order_id] = (
            stocked + 1,
            booked + (has.booked >= quantity),
            ready + (has.there >= quantity),
        )
    return counts


async def _by_goods(
    db: AsyncSession, order_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, tuple[bool, bool]]:
    """(all booked, all there) of orders that need goods (BR-SAL-008). Nobody says when services
    are ready."""
    counts = await _counts(db, order_ids)
    return {one: (all_ == booked, all_ == ready) for one, (all_, booked, ready) in counts.items()}


async def follow_goods(db: AsyncSession, order_ids: Collection[uuid.UUID]) -> None:
    """The goods of these orders have changed."""
    await db.flush()
    found = await _by_goods(db, order_ids)
    for order in await own.lock(db, order_ids):
        booked, ready = found.get(order.id, (False, False))
        same = (order.goods_booked, order.goods_ready) == (booked, ready)
        if order.status != "confirmed" or same:
            continue
        before = order.state
        await own.set_goods(db, order.id, booked=booked, ready=ready)
        await db.refresh(order)
        customer = await repository.customer_by_id(db, order.customer_id)
        assert customer is not None  # rows of customers stay
        shown = {"status": (before, order.state)}
        await record(db, "status", "customer_order", order.id, _label(order, customer), shown)


async def follow_item(db: AsyncSession, item_id: uuid.UUID) -> None:
    """The item is kept in stock from now on, or no more: other lines count."""
    await follow_goods(db, await own.confirmed_with(db, item_id))


async def names_of(db: AsyncSession, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    return await own.codes(db, ids)


def _need(order: CustomerOrder, line: CustomerOrderLine) -> inventory.bookings.Need:
    assert line.item_id is not None  # only items are booked
    day = line.deliver_on or order.deliver_on
    return bookings.Need(order.id, line.id, line.item_id, day)


async def _hold_goods(
    db: AsyncSession, order_id: uuid.UUID, item_ids: Collection[uuid.UUID | None]
) -> set[uuid.UUID]:
    """Nobody else changes the goods of these items until the end of the transaction, nor this
    order or those that may get something of them."""
    found = {one for one in item_ids if one is not None}
    await inventory.lock_items(db, found)
    await items.hold_items(db, found)  # whether they are kept in stock
    await own.lock(db, {order_id} | await bookings.waiting(db, found))
    return found


async def _with_goods(db: AsyncSession, order_id: uuid.UUID) -> OrderView:
    """To book or release: locked, and confirmed."""
    found = await _view(db, order_id)
    held = await _hold_goods(db, order_id, {one.line.item_id for one in found.lines})
    view = await _view(db, order_id, lock=True)
    order = view.order
    if order.status != "confirmed" or order.is_shipped or order.deleted_at is not None:
        raise quotations.wrong_status()
    if not held.issuperset({i for one in view.lines if (i := one.line.item_id)}):
        raise AppError(409, "conflict", "error.conflict")  # another item since
    return view


async def _booked(db: AsyncSession, order_id: uuid.UUID, before: Mapping[str, Any]) -> OrderView:
    """The order after booking or releasing, which is no change of the order itself."""
    await follow_goods(db, {order_id})
    view = await _view(db, order_id, lock=True)
    after = _in_words(view)
    if after["goods"] != before["goods"]:
        shown = {"goods": (before["goods"], after["goods"])}
        label = _label(view.order, view.customer)
        await record(db, "update", "customer_order", order_id, label, shown)
    return view


def _lines_of(view: OrderView, line_id: uuid.UUID | None) -> list[LineView]:
    found = [one for one in view.lines if line_id is None or one.line.id == line_id]
    if not found and line_id is not None:
        raise wrong("line_id")
    return found


async def book(database: Database, order_id: uuid.UUID, line_id: uuid.UUID | None) -> OrderView:
    """For all lines or for one: what there is, and a gap for the rest."""
    async with database.begin() as db:
        view = await _with_goods(db, order_id)
        before = _in_words(view)
        for one in _lines_of(view, line_id):
            if one.is_stocked and one.open:
                await bookings.want(db, _need(view.order, one.line), one.open)
        return await _booked(db, order_id, before)


async def book_lot(
    database: Database,
    sent: Submission,
    order_id: uuid.UUID,
    line_id: uuid.UUID,
    lot_id: uuid.UUID,
    quantity: Decimal,
) -> OrderView:
    async with database.begin() as db:
        if (earlier := await earlier_result(db, sent)) is not None:
            return await _view(db, earlier)
        view = await _with_goods(db, order_id)
        before = _in_words(view)
        [one] = _lines_of(view, line_id)
        if not one.is_stocked:
            raise wrong("line_id", "item_not_stocked")
        need = _need(view.order, one.line)
        await bookings.choose(db, need, lot_id, quantity, one.open)
        await remember(db, sent, order_id)
        return await _booked(db, order_id, before)


async def release(
    database: Database,
    order_id: uuid.UUID,
    line_id: uuid.UUID | None,
    booking_id: uuid.UUID | None,
) -> OrderView:
    """Everything, one line, or one booking of a line. Nobody gets the goods by itself: somebody
    wants to decide who does."""
    async with database.begin() as db:
        view = await _with_goods(db, order_id)
        before = _in_words(view)
        lines = [one.line.id for one in _lines_of(view, line_id)]
        if booking_id is None:
            await bookings.release(db, lines)
        elif not await bookings.release_one(db, lines, booking_id):
            raise wrong("booking_id")
        return await _booked(db, order_id, before)


async def _give_back(db: AsyncSession, view: OrderView) -> None:
    """The order needs nothing any more; others that wait get it."""
    await bookings.release(db, [one.line.id for one in view.lines])
    freed = {one.line.item_id for one in view.lines if one.line.item_id and one.goods.kept}
    await follow_goods(db, await bookings.serve(db, freed))


type Was = tuple[uuid.UUID | None, Decimal, inventory.bookings.Goods]


def _as_they_are(view: OrderView) -> dict[uuid.UUID, Was]:
    """(item, quantity to be shipped, goods) of each line: saving changes the rows themselves."""
    return {one.line.id: (one.line.item_id, one.open, one.goods) for one in view.lines}


async def _adjust_goods(
    db: AsyncSession, before: Mapping[uuid.UUID, Was], after: OrderView
) -> None:
    """The bookings of a confirmed order after its lines or days have changed (FR-SAL-16)."""
    order, now = after.order, {one.line.id: one for one in after.lines}
    freed: set[uuid.UUID] = set()
    for old, (item_id, quantity, goods) in before.items():
        wanted = goods.booked + goods.missing
        if not wanted or item_id is None:
            continue
        line = now.get(old)
        if line is None or line.line.item_id != item_id:
            await bookings.release(db, [old])
            if goods.booked:
                freed.add(item_id)
            continue
        await bookings.needed_on(db, old, line.line.deliver_on or order.deliver_on)
        # a line that was booked in part by hand stays so
        new = line.open
        target = new if wanted >= quantity else min(wanted, new)
        if target < goods.booked:  # only then: goods released by hand wait for a decision
            freed.add(item_id)
        if target != wanted:
            await bookings.want(db, _need(order, line.line), target)
    served = await bookings.serve(db, freed)
    await follow_goods(db, served - {order.id})
    found = await _by_goods(db, {order.id})
    order.goods_booked, order.goods_ready = found.get(order.id, (False, False))


# ---- writing


async def _beginning(db: AsyncSession, customer: Customer) -> dict[str, Any]:
    defaults = await settings.company_settings(db)
    addresses = await repository.parts_of(db, CustomerAddress, customer.id)
    preferred = [one for kind in ("shipping", "billing") for one in addresses if one.kind == kind]
    chosen = next((one for one in preferred if one.is_default), None)
    return {
        **quotations.terms_for(customer, defaults.tax_rate),
        "shipping_address": quotations.address_text(chosen) if chosen else None,
    }


async def _customer(db: AsyncSession, customer_id: uuid.UUID) -> Customer:
    customer = await inquiries.hold_customer(db, customer_id)
    if customer.deleted_at is not None:
        raise uses_deleted([f"{customer.code} {customer.name}"])
    return customer


async def create(
    database: Database,
    sent: Submission,
    *,
    customer_id: uuid.UUID | None,
    quotation_id: uuid.UUID | None,
    copy_of_id: uuid.UUID | None,
    manager_id: uuid.UUID | None,
) -> OrderView:
    """For a customer, from an accepted quotation, or like another order: one of them."""
    if sum(one is not None for one in (customer_id, quotation_id, copy_of_id)) != 1:
        raise wrong("customer_id")
    code = await take_number(database, "customer_order", own.order_has_code)
    try:
        async with database.begin() as db:
            if (earlier := await earlier_result(db, sent)) is not None:
                return await _view(db, earlier)
            lines: list[Line] = []
            if quotation_id is not None:
                values, lines = await _from_quotation(db, quotation_id)
            elif copy_of_id is not None:
                values, lines = await _like(db, copy_of_id)
            else:
                assert customer_id is not None  # one of the three is there
                customer = await _customer(db, customer_id)
                values = {"customer_id": customer.id, **await _beginning(db, customer)}
            values.setdefault("manager_id", manager_id)
            view = await _added(db, code, values, lines)
            await remember(db, sent, view.order.id)
            return view
    except IntegrityError as error:
        raise _refusal(error) from None


async def _added(
    db: AsyncSession, code: str, values: Mapping[str, Any], lines: Sequence[Line]
) -> OrderView:
    order = CustomerOrder(code=code, status="draft", **values)
    db.add(order)
    await db.flush()
    await own.save_lines(db, order.id, [{**line, "id": None} for line in lines])
    view = await _summed(db, order.id)
    content = {k: (None, v) for k, v in _in_words(view).items() if v is not None}
    label = _label(order, view.customer)
    await record(db, "create", "customer_order", order.id, label, _hidden(content))
    return view


async def _from_quotation(
    db: AsyncSession, quotation_id: uuid.UUID
) -> tuple[dict[str, Any], list[Line]]:
    """AC-SAL-19. What the customer has accepted is taken as it is, also an item that is not for
    sale any more."""
    view = await quotations.view(db, quotation_id)
    customer = await _customer(db, view.customer.id)
    used = [one.line.item_id for one in view.current.lines]
    await quotations.hold_items(db, used)
    view = await quotations.view(db, quotation_id, lock=True)
    quotation, version = view.quotation, view.current.version
    if quotation.deleted_at is not None:
        raise AppError(409, "record_deleted", "error.record_deleted")
    if version.status != "accepted":
        raise _not_accepted(quotation.code)
    if [one.line.item_id for one in view.current.lines] != used:  # another version since
        raise AppError(409, "conflict", "error.conflict")
    values = {
        **await _beginning(db, customer),
        "customer_id": customer.id,
        "quotation_id": quotation.id,
        "quotation_number": version.number,
        "manager_id": quotation.manager_id,
        "contact_name": version.contact_name,
        "currency": version.currency,
        "language": version.language,
        "tax_rate": version.tax_rate,
        "discount": version.discount,
        "delivery_terms": version.delivery,
        "payment_days": version.payment_days,
        "payment_from": version.payment_from,
        "notes": version.notes,
    }
    lines: list[Line] = [
        {
            "item_id": one.line.item_id,
            "unit_id": one.line.unit_id,
            "description": one.line.description,
            "discount": one.line.discount,
            "quantity": price.quantity,
            "price": price.price,
            "deliver_on": None,
        }
        for one in view.current.lines
        for price in one.prices
        if price.chosen
    ]
    return values, lines


def _not_accepted(code: str) -> AppError:
    details = {"name": code}
    return AppError(409, "quotation_not_accepted", "error.quotation_not_accepted", None, details)


async def _like(db: AsyncSession, order_id: uuid.UUID) -> tuple[dict[str, Any], list[Line]]:
    """AC-SAL-29; its lines may have changed since they were read, which does not matter."""
    view = await _view(db, order_id)
    values = await _terms_of(db, view)
    await quotations.hold_items(db, [one.line.item_id for one in view.lines])
    fields = [name for name in _LINE_FIELDS if name != "deliver_on"]
    lines = [{name: getattr(one.line, name) for name in fields} for one in view.lines]
    return values, [{**one, "deliver_on": None} for one in lines]


async def _terms_of(db: AsyncSession, view: OrderView) -> dict[str, Any]:
    customer = await _customer(db, view.customer.id)
    return {name: getattr(view.order, name) for name in _TERMS} | {"customer_id": customer.id}


async def _summed(db: AsyncSession, order_id: uuid.UUID) -> OrderView:
    """As it is now; the list shows its sum."""
    await db.flush()
    view = await _view(db, order_id)
    sums = view.sums
    view.order.gross = sums.gross if sums else None
    await db.flush()
    return view


async def _open(
    db: AsyncSession,
    order_id: uuid.UUID,
    version: int,
    *statuses: str,
    also: Collection[uuid.UUID | None] = (),
    goods: bool = False,
) -> OrderView:
    """Locked after its items and those of `also`, not deleted, and in one of these states.
    `goods`: bookings may change."""
    found = await _view(db, order_id)
    used = {one.line.item_id for one in found.lines} | set(also)
    if goods:
        await _hold_goods(db, order_id, used)
    if wanted := {one for one in used if one is not None}:
        await items.hold_items(db, wanted)
    view = await _view(db, order_id, lock=True)
    if view.order.deleted_at is not None:
        raise AppError(409, "record_deleted", "error.record_deleted")
    await check_version(db, "customer_order", view.order, version)
    if view.order.status not in statuses or view.order.is_shipped:
        raise quotations.wrong_status()
    return view


async def _saved(db: AsyncSession, view: OrderView, before: Mapping[str, Any]) -> OrderView:
    after = await _summed(db, view.order.id)
    if differences := changed(before, _in_words(after)):
        own.touch(after.order)  # the lines belong to it
        label = _label(after.order, after.customer)
        shown = _hidden(differences)
        await record(db, "update", "customer_order", after.order.id, label, shown)
    return after


async def update(
    database: Database, order_id: uuid.UUID, version: int, values: dict[str, Any]
) -> OrderView:
    """`values` has only what changes; `lines` are all of them."""
    lines = values.pop("lines", None)
    try:
        async with database.begin() as db:
            also = [line["item_id"] for line in lines or ()]
            goods = lines is not None or "deliver_on" in values
            states = ("draft", "confirmed")
            view = await _open(db, order_id, version, *states, also=also, goods=goods)
            order, before, were = view.order, _in_words(view), _as_they_are(view)
            if "manager_id" in values:
                await check_manager(db, values["manager_id"], order.manager_id)
            for name, value in values.items():
                setattr(order, name, value)
            if lines is not None:
                present = [one.line for one in view.lines]
                settled = await _settled(db, lines, present)
                shipped = {one.id: one.shipped for one in present}
                # the same content is no change, whichever IDs came with it
                if _contents(settled) != _contents([vars(one) for one in present]):
                    await _check_shipped(db, present, settled)
                    await own.save_lines(db, order_id, settled, present)
                    order.is_shipped = _all_shipped(
                        [(one["quantity"], shipped.get(one["id"], Decimal(0))) for one in settled]
                    )
                    if order.status == "confirmed":
                        view = await _view(db, order_id)
                        _check_complete(view)
                        await _fix_boms(db, view)
            if goods and order.status == "confirmed":
                await db.flush()
                await _adjust_goods(db, were, await _view(db, order_id))
            return await _saved(db, view, before)
    except IntegrityError as error:
        raise _refusal(error) from None


async def confirm(database: Database, order_id: uuid.UUID, version: int) -> OrderView:
    async with database.begin() as db:
        view = await _open(db, order_id, version, "draft")
        before = _in_words(view)
        _check_complete(view)
        await quotations.hold_items(db, [one.line.item_id for one in view.lines])
        await _fix_boms(db, view)
        view.order.status, view.order.confirmed_at = "confirmed", utcnow()
        view.order.document = await sides_of(db, view)
        return await _saved(db, view, before)


async def _check_shipped(
    db: AsyncSession, present: Sequence[CustomerOrderLine], after: Sequence[Line]
) -> None:
    """What has left stays in the order, and what is to leave as long as its shipment is there."""
    kept = {line["id"]: line for line in after}
    gone = {
        line.id
        for line in present
        if line.id not in kept
        or (kept[line.id]["item_id"], kept[line.id]["unit_id"]) != (line.item_id, line.unit_id)
    }
    for shipments_with in _shipments_with:
        if gone and (names := await shipments_with(db, gone)):
            raise in_use(names)
    for line in present:
        same = kept.get(line.id)
        if line.shipped and (
            same is None
            or same["item_id"] != line.item_id
            or same["unit_id"] != line.unit_id
            or same["quantity"] < line.shipped
        ):
            raise AppError(409, "line_shipped", "error.line_shipped", ["lines"])


def _all_shipped(lines: Sequence[tuple[Decimal, Decimal]]) -> bool:
    """(ordered, shipped) of each"""
    return any(shipped for _, shipped in lines) and all(q <= shipped for q, shipped in lines)


# Of the module that ships, which comes later: the numbers of shipments that were not sent yet.
type Shipments = Callable[[AsyncSession, uuid.UUID], Awaitable[list[str]]]
type ShipmentsWith = Callable[[AsyncSession, Collection[uuid.UUID]], Awaitable[list[str]]]
_shipments: list[Shipments] = []
_shipments_with: list[ShipmentsWith] = []


def ask_before_undoing(shipments_of: Shipments, shipments_with: ShipmentsWith) -> None:
    """Of an order, and with one of these lines."""
    _shipments[:], _shipments_with[:] = [shipments_of], [shipments_with]


async def _check_undo(db: AsyncSession, view: OrderView) -> None:
    if any(one.line.shipped for one in view.lines):
        raise AppError(409, "already_shipped", "error.already_shipped")
    for shipments_of in _shipments:
        if names := await shipments_of(db, view.order.id):
            raise in_use(names)


async def reopen(database: Database, order_id: uuid.UUID, version: int) -> OrderView:
    """A draft again, which gets its BOMs when it is confirmed the next time."""
    async with database.begin() as db:
        view = await _open(db, order_id, version, "confirmed", goods=True)
        await _check_undo(db, view)
        before = _in_words(view)
        await _give_back(db, view)
        for one in view.lines:
            one.line.bom_id = one.line.bom_revision = None
        view.order.status, view.order.confirmed_at = "draft", None
        view.order.document = None
        view.order.goods_booked = view.order.goods_ready = False
        return await _saved(db, view, before)


async def use_current_boms(database: Database, order_id: uuid.UUID, version: int) -> OrderView:
    """AC-SAL-35: somebody has decided that the order gets what the BOMs say now."""
    async with database.begin() as db:
        view = await _open(db, order_id, version, "confirmed")
        before = _in_words(view)
        await _fix_boms(db, view, renew=True)
        return await _saved(db, view, before)


async def cancel(database: Database, order_id: uuid.UUID, version: int) -> OrderView:
    async with database.begin() as db:
        view = await _open(db, order_id, version, "confirmed", goods=True)
        await _check_undo(db, view)
        before = _in_words(view)
        await _give_back(db, view)
        view.order.status = "canceled"
        view.order.goods_booked = view.order.goods_ready = False
        return await _saved(db, view, before)


async def delete(database: Database, order_id: uuid.UUID, version: int) -> None:
    async with database.begin() as db:
        view = await _open(db, order_id, version, "draft")
        view.order.deleted_at = utcnow()
        await record(db, "delete", "customer_order", order_id, _label(view.order, view.customer))


async def restore(database: Database, order_id: uuid.UUID, version: int) -> OrderView:
    async with database.begin() as db:
        view = await _view(db, order_id)
        customer = await inquiries.hold_customer(db, view.customer.id)
        used = {one.item.id for one in view.lines if one.item}
        held = await items.hold_items(db, used) if used else {}
        source = view.order.quotation_id
        quotation = await quotations.view(db, source, lock=True) if source else None
        view = await _view(db, order_id, lock=True)
        order = view.order
        await check_version(db, "customer_order", order, version)
        if order.deleted_at is None:
            return view
        gone = [f"{one.code} {one.name}" for one in [customer, *held.values()] if one.deleted_at]
        if gone:
            raise uses_deleted(gone)
        if quotation is not None:  # it may have been taken back, as this order did not count
            current = quotation.current.version
            if (current.number, current.status) != (order.quotation_number, "accepted"):
                raise _not_accepted(quotation.quotation.code)
        order.deleted_at = None
        await record(db, "restore", "customer_order", order_id, _label(order, customer))
        return view


def _refusal(error: IntegrityError) -> Exception:
    match broken_constraint(error):
        case "uq_customer_order_tenant_id_code":
            return AppError(409, "number_taken", "error.number_taken", ["code"])
        case "fk_customer_order_tenant_id_manager_id":  # removed in this moment
            return wrong("manager_id")
        case "fk_customer_order_line_tenant_id_unit_id":
            return wrong("lines", "unknown_unit")
        case _:
            return error


# ---- for shipments


async def to_ship(
    db: AsyncSession, order_id: uuid.UUID, *, lock: bool = False, also_deleted: bool = False
) -> OrderView:
    view = await _view(db, order_id, lock=lock)
    if view.order.deleted_at is not None and not also_deleted:
        raise AppError(409, "record_deleted", "error.record_deleted")
    return view


def need_of(view: OrderView, line_id: uuid.UUID) -> inventory.bookings.Need:
    [one] = _lines_of(view, line_id)
    return _need(view.order, one.line)


async def add_shipped(
    db: AsyncSession, order_id: uuid.UUID, quantities: Mapping[uuid.UUID, Decimal]
) -> None:
    """So many more of each line have left, below 0: have come back; the status follows. No other
    version: who edits the order meanwhile has no conflict, and saving checks what has left."""
    view = await _view(db, order_id, lock=True)
    order, before = view.order, _in_words(view)
    for one in view.lines:
        one.line.shipped += quantities.get(one.line.id, Decimal(0))
    all_ = _all_shipped([(one.line.quantity, one.line.shipped) for one in view.lines])
    await db.flush()
    booked, ready = (await _by_goods(db, {order_id})).get(order_id, (False, False))
    await own.set_goods(db, order_id, booked=booked, ready=ready, shipped=all_)
    await db.refresh(order)
    after = await _view(db, order_id)
    if differences := changed(before, _in_words(after)):
        shown = _hidden(differences)
        await record(db, "update", "customer_order", order_id, _label(order, view.customer), shown)


# ---- for feedback, and the end of an order


async def take_order_number(database: Database) -> str:
    return await take_number(database, "customer_order", own.order_has_code)


async def replacement(
    db: AsyncSession,
    code: str,
    order_id: uuid.UUID,
    *,
    description: str,
    item_id: uuid.UUID | None,
    unit_id: uuid.UUID,
    quantity: Decimal,
) -> OrderView:
    """A draft for the same customer with goods that cost nothing (FR-FBK-03)."""
    view = await _view(db, order_id)
    values = await _terms_of(db, view) | {
        "manager_id": view.order.manager_id,
        "customer_reference": view.order.customer_reference,
        "notes": None,  # they were about the other delivery
    }
    await quotations.hold_items(db, [item_id])
    line: Line = {
        "description": description,
        "item_id": item_id,
        "unit_id": unit_id,
        "quantity": quantity,
        "price": Decimal(0),
        "discount": Decimal(0),
        "deliver_on": None,
    }
    try:
        return await _added(db, code, values, [line])
    except IntegrityError as error:
        raise _refusal(error) from None


async def close(db: AsyncSession, order_id: uuid.UUID, version: int) -> CustomerOrder:
    """Whoever calls this holds the order, and has seen that nothing is left to do."""
    view = await _view(db, order_id, lock=True)
    order = view.order
    await check_version(db, "customer_order", order, version)
    if order.closed_at is None:
        await _set_closed(db, view, utcnow())
    return order


async def open_again(
    db: AsyncSession, order_id: uuid.UUID, version: int | None = None
) -> CustomerOrder:
    """Without a version: something about it has to be done after all."""
    view = await _view(db, order_id, lock=True)
    order = view.order
    if version is not None:
        await check_version(db, "customer_order", order, version)
    if order.closed_at is not None:
        await _set_closed(db, view, None)
    return order


async def _set_closed(db: AsyncSession, view: OrderView, at: datetime | None) -> None:
    order, before = view.order, view.order.state
    order.closed_at = at
    await db.flush()
    shown = {"status": (before, order.state)}
    label = _label(order, view.customer)
    await record(db, "status", "customer_order", order.id, label, shown)


@dataclass(frozen=True)
class Quoted:
    """What one piece of each line of an order was thought to cost; None: nobody knew."""

    unit_costs: dict[uuid.UUID, Decimal | None]
    rate: Decimal | None  # then; None also if the order has another currency than the offer


async def quoted(db: AsyncSession, view: OrderView) -> Quoted | None:
    """For an order that was made from a quotation."""
    order = view.order
    if order.quotation_id is None or order.quotation_number is None:
        return None
    rows = await own.quoted_costs(db, order.quotation_id, order.quotation_number)
    costs: dict[uuid.UUID, Decimal | None] = {}
    for one in view.lines:
        line = one.line
        same = [
            row
            for row in rows
            if row.item_id == line.item_id and (line.item_id or row.description == line.description)
        ]
        # one item can stand there twice, each time for another quantity
        same.sort(key=lambda row: row.quantity != line.quantity)
        first = same[0] if same else None
        costs[line.id] = first.unit_cost if first and first.cost_complete else None
    same_currency = rows and rows[0].currency == order.currency
    return Quoted(costs, rows[0].exchange_rate if same_currency else None)


# ---- on paper


async def sides_of(db: AsyncSession, view: OrderView) -> dict[str, Any]:
    return {
        "seller": await settings.letterhead(db),
        "buyer": await quotations.printed_customer(db, view.customer),
        **paper.kept_names(
            view.order.manager_id,
            view.manager_name,
            {one.line.unit_id: one.unit_name for one in view.lines},
        ),
    }


async def document(database: Database, order_id: uuid.UUID) -> tuple[str, bytes]:
    """(name of the file, PDF) of the confirmation, or of its draft (FR-DOC-09)."""
    async with database.begin() as db:
        view = await _view(db, order_id)
        sides = view.order.document or await sides_of(db, view)
        logo = await settings.logo_of(db, sides["seller"])
    order = view.order
    made_at = order.confirmed_at or utcnow()
    several = any(one.line.deliver_on not in (None, order.deliver_on) for one in view.lines)
    content = paper.Content(
        kind="confirmation",
        number=None,
        is_draft=order.status == "draft",
        is_canceled=order.status == "canceled",
        language=order.language,
        currency=order.currency,
        tax_rate=order.tax_rate,
        discount=order.discount,
        dated=made_at.astimezone(ZONE).date(),
        valid_until=None,
        quotation=view.quotation_code,
        reference=order.customer_reference,
        deliver_on=None if several else order.deliver_on,
        payment_days=order.payment_days,
        payment_from=order.payment_from,
        contact_name=order.contact_name,
        ship_to=order.shipping_address,
        delivery=order.delivery_terms,
        notes=order.notes,
        lines=[
            paper.Line(
                one.line.description,
                sides["units"].get(str(one.line.unit_id), one.unit_name),
                one.line.discount,
                [paper.Offer(one.line.quantity, one.line.price, view.amount(one.line))],
                day=one.needed_on if several else None,
            )
            for one in view.lines
        ],
        sums=view.sums,
    )
    manager = paper.manager_in(sides, order.manager_id, view.manager_name)
    made = await pdf.document(
        content,
        {**sides, "code": order.code, "manager": manager},
        logo,
        title=f"{order.code} {sides['buyer']['name']}",
        made_at=made_at,
        identifier=order.id.hex,
    )
    return f"{paper.file_name(order.code, 'order')}.pdf", made


# ---- sums of what is being typed


def calculate(
    *, currency: str, discount: Decimal, tax_rate: Decimal, lines: Sequence[Mapping[str, Any]]
) -> tuple[list[Decimal | None], sales.Sums | None]:
    decimals = sales.decimals_of(currency)
    amounts = [
        None
        if one["price"] is None
        else sales.line_sum(one["quantity"], one["price"], one["discount"], decimals)
        for one in lines
    ]
    known = [amount for amount in amounts if amount is not None]
    complete = bool(amounts) and len(known) == len(amounts)
    return amounts, sales.document(known, discount, tax_rate, decimals) if complete else None
