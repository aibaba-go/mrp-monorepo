"""Purchase orders and receiving (FR-PUR-02 to 07, 13, 16 to 18).

From ordering to receiving, each line of an item that is kept in stock has a lot with the goods
that are expected (`inventory.expected`), which orders of customers can book. Locks are taken in
one order: vendor, goods of the items, items, purchase order, orders of customers.
"""

import uuid
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Literal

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
from app.domain import exact, purchasing, sales
from app.integrations import pdf
from app.modules.identity import service as identity
from app.modules.inventory import service as inventory
from app.modules.items import service as items
from app.modules.items.service import Item
from app.modules.purchasing import order_repository as own
from app.modules.purchasing import repository
from app.modules.purchasing.models import PurchaseOrder, PurchaseOrderLine, PurchaseTerm, Vendor
from app.modules.settings import service as settings

type Database = async_sessionmaker[AsyncSession]
type Line = dict[str, Any]
expected = inventory.expected

_FIELDS = (
    "code",
    "status",
    "vendor_reference",
    "currency",
    "exchange_rate",
    "tax_rate",
    "discount",
    "fees",
    "expected_on",
    "notes",
    "internal_notes",
)
# The costs of goods that are there already come from these.
_COSTING = ("currency", "exchange_rate", "discount", "fees")
_LINE_FIELDS = (
    "item_id",
    "unit_id",
    "description",
    "vendor_part_no",
    "quantity",
    "vendor_unit",
    "conversion",
    "price",
    "expected_on",
)
MOST_LINES = 100


def _pieces(quantity: Decimal, conversion: Decimal) -> Decimal:
    return exact.rounded(exact.multiply(quantity, conversion), 4)


@dataclass(frozen=True)
class LineView:
    line: PurchaseOrderLine
    item: Item | None
    unit_name: str

    @property
    def is_stocked(self) -> bool:
        return self.item is not None and self.item.is_stocked

    @property
    def is_open(self) -> bool:
        return self.line.received_at is None

    @property
    def pieces(self) -> Decimal:
        """In stock units."""
        return _pieces(self.line.quantity, self.line.conversion)


@dataclass(frozen=True)
class OrderView:
    order: PurchaseOrder
    vendor: Vendor
    manager_name: str | None
    lines: Sequence[LineView]

    def amount(self, line: PurchaseOrderLine) -> Decimal | None:
        if line.price is None:
            return None
        decimals = sales.decimals_of(self.order.currency)
        return sales.line_sum(line.quantity, line.price, Decimal(0), decimals)

    @property
    def sums(self) -> sales.Sums | None:
        """Without the fees; None while a price is missing."""
        found = [self.amount(one.line) for one in self.lines]
        amounts = [amount for amount in found if amount is not None]
        if not found or len(amounts) < len(found):
            return None
        return sums_of(self.order.currency, amounts, self.order.discount, self.order.tax_rate)

    @property
    def gross(self) -> Decimal | None:
        sums = self.sums
        return sums.gross + self.order.fees if sums else None

    def cost(self, one: LineView) -> Decimal:
        """Of one stock unit, not rounded (BR-CST-004)."""
        order, line = self.order, one.line
        assert line.price is not None and order.exchange_rate is not None  # it was ordered
        amounts = [amount for each in self.lines if (amount := self.amount(each.line)) is not None]
        fees = purchasing.share_of(
            order.fees, self.amount(line) or Decimal(0), sum(amounts, Decimal(0))
        )
        return purchasing.cost_of_piece(
            line.price, line.conversion, order.discount, order.exchange_rate, fees, one.pieces
        )

    def day(self, line: PurchaseOrderLine) -> date | None:
        return line.expected_on or self.order.expected_on

    @property
    def is_overdue(self) -> bool:
        days = [day for one in self.lines if one.is_open and (day := self.day(one.line))]
        return _is_late(self.order, min(days, default=None))


def sums_of(
    currency: str, amounts: Sequence[Decimal], discount: Decimal, tax_rate: Decimal
) -> sales.Sums:
    return sales.document(amounts, discount, tax_rate, sales.decimals_of(currency))


@dataclass(frozen=True)
class ListedOrder:
    order: PurchaseOrder
    vendor: Vendor
    lines: int
    received_lines: int
    next_on: date | None  # when the next of its goods are expected
    manager_name: str | None

    @property
    def is_overdue(self) -> bool:
        return _is_late(self.order, self.next_on)


@dataclass(frozen=True)
class OrderFilter:
    status: str | None = None  # None: all but the canceled ones
    manager_id: uuid.UUID | None = None
    vendor_id: uuid.UUID | None = None
    deleted: bool = False


def _is_late(order: PurchaseOrder, day: date | None) -> bool:
    return order.status == "ordered" and day is not None and day < local_today()


def _label(order: PurchaseOrder, vendor: Vendor) -> str:
    return f"{order.code} {vendor.name}"


def _wrong_status() -> AppError:
    return AppError(409, "wrong_status", "error.wrong_status")


# ---- who uses what


async def _users(db: AsyncSession, *conditions: ColumnElement[bool]) -> list[str]:
    return [_label(order, vendor) for order, vendor in await own.orders_where(db, *conditions)]


async def users_of_vendor(db: AsyncSession, vendor_id: uuid.UUID) -> list[str]:
    return await _users(db, *own.ALIVE, PurchaseOrder.vendor_id == vendor_id)


async def users_of_item(db: AsyncSession, item_id: uuid.UUID) -> list[str]:
    return await _users(db, *own.ALIVE, own.has_line(PurchaseOrderLine.item_id == item_id))


async def open_for_item(db: AsyncSession, item_id: uuid.UUID) -> list[str]:
    """Orders of which it is still to come: whether it is kept in stock decides what arrives."""
    line = PurchaseOrderLine
    coming = own.has_line((line.item_id == item_id) & line.received_at.is_(None))
    return await _users(db, PurchaseOrder.status == "ordered", coming)


async def users_of_unit(db: AsyncSession, unit_id: uuid.UUID) -> tuple[list[str], list[str]]:
    """(present, deleted) ones"""
    uses = own.has_line(PurchaseOrderLine.unit_id == unit_id)
    return (
        await _users(db, uses, PurchaseOrder.deleted_at.is_(None)),
        await _users(db, uses, PurchaseOrder.deleted_at.is_not(None)),
    )


async def names_of(db: AsyncSession, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    return await own.codes(db, ids)


# ---- reading


async def list_page(
    database: Database, query: ListQuery, wanted: OrderFilter
) -> tuple[list[ListedOrder], int, bool]:
    conditions: list[ColumnElement[bool]] = [
        PurchaseOrder.deleted_at.is_not(None)
        if wanted.deleted
        else PurchaseOrder.deleted_at.is_(None),
        PurchaseOrder.status == wanted.status
        if wanted.status
        else PurchaseOrder.status != "canceled",
    ]
    if wanted.manager_id is not None:
        conditions.append(PurchaseOrder.manager_id == wanted.manager_id)
    if wanted.vendor_id is not None:
        conditions.append(PurchaseOrder.vendor_id == wanted.vendor_id)
    async with database.begin() as db:
        rows, total, more = await own.list_orders(db, conditions, query)
        names = {member.id: member.name for member in await identity.member_names(db)}
    listed = [
        ListedOrder(order, vendor, lines, received, day, names.get(order.manager_id or order.id))
        for order, vendor, lines, received, day in rows
    ]
    return listed, total, more


async def get(database: Database, order_id: uuid.UUID) -> OrderView:
    async with database.begin() as db:
        return await _view(db, order_id)


async def _view(db: AsyncSession, order_id: uuid.UUID, *, lock: bool = False) -> OrderView:
    row = await own.order_by_id(db, order_id, lock=lock)
    if row is None:
        raise not_found()
    order, vendor = row
    manager = await identity.member_name(db, order.manager_id) if order.manager_id else None
    lines = [LineView(*line) for line in await own.lines_of(db, order_id)]
    return OrderView(order, vendor, manager.name if manager else None, lines)


def _in_words(view: OrderView) -> dict[str, Any]:
    """An order as the action log shows it. `prices` tells only that they have changed: not
    everybody who sees orders may see costs (BR-GEN-016)."""
    order = view.order
    state = {name: getattr(order, name) for name in _FIELDS if name != "exchange_rate"}
    state["expected_on"] = order.expected_on.isoformat() if order.expected_on else None
    for name in ("tax_rate", "discount"):
        state[name] = plain(state[name])
    del state["fees"]

    def words(one: LineView) -> str:
        line = one.line
        item = f" ({one.item.code})" if one.item else ""
        unit = line.vendor_unit or one.unit_name
        day = f", {line.expected_on.isoformat()}" if line.expected_on else ""
        came = f", ✓ {line.received_at.astimezone(ZONE).date()}" if line.received_at else ""
        return f"{line.description}{item}: {plain(line.quantity)} {unit}{day}{came}"

    prices = [plain(p) if (p := one.line.price) is not None else "?" for one in view.lines]
    rate = plain(order.exchange_rate) if order.exchange_rate is not None else "?"
    return state | {
        "vendor": f"{view.vendor.code} {view.vendor.name}",
        "manager": view.manager_name,
        "lines": "; ".join(words(one) for one in view.lines) or None,
        "prices": "; ".join([*prices, rate, plain(order.fees)]),
    }


def _hidden(changes: Changes) -> dict[str, tuple[Any, Any] | None]:
    return {name: None if name == "prices" else both for name, both in changes.items()}


# ---- what a vendor asks for an item


@dataclass(frozen=True)
class Proposal:
    vendor_part_no: str | None
    vendor_unit: str | None
    conversion: Decimal
    quantity: Decimal | None
    price: Decimal | None
    expected_on: date


async def propose(
    database: Database, vendor_id: uuid.UUID, item_id: uuid.UUID, needed: Decimal | None
) -> Proposal:
    """For so many stock units, from the terms of the vendor (BR-PUR-002 to 004)."""
    async with database.begin() as db:
        row = await repository.vendor_by_id(db, vendor_id)
        if row is None:
            raise wrong("vendor_id")
        found = await repository.terms_of_item(db, item_id)
    return proposal_of(row, [t for t, _, _, vendor in found if vendor.id == vendor_id], needed)


def proposal_of(row: Vendor, own_terms: Sequence[PurchaseTerm], needed: Decimal | None) -> Proposal:
    """`own_terms`: of this vendor for one item."""
    terms = sorted(
        own_terms,
        key=lambda t: purchasing.rank(t.priority, t.price, t.conversion, Decimal(1), t.id),
    )
    least = needed or Decimal(0)
    fits = (t for t in terms if exact.multiply(t.min_quantity, t.conversion) <= least)
    term = next(fits, terms[0] if terms else None)
    days = row.lead_time_days or 0
    if term is None:
        return Proposal(None, None, Decimal(1), needed, None, local_today() + timedelta(days=days))
    if term.lead_time_days is not None:
        days = term.lead_time_days
    return Proposal(
        term.vendor_part_no,
        term.vendor_unit,
        term.conversion,
        purchasing.order_quantity(
            least, term.conversion, term.min_quantity, whole_units=term.whole_units_only
        )
        or None,
        term.price,
        local_today() + timedelta(days=days),
    )


# ---- lines


async def _held(db: AsyncSession, ids: Collection[uuid.UUID | None]) -> dict[uuid.UUID, Item]:
    """Nobody deletes them until the end of the transaction."""
    wanted = {one for one in ids if one is not None}
    held = await items.hold_items(db, wanted) if wanted else {}
    if len(held) < len(wanted):
        raise wrong("lines")
    if gone := [f"{i.code} {i.name}" for i in held.values() if i.deleted_at is not None]:
        raise uses_deleted(gone)
    return held


async def _settled(
    db: AsyncSession, lines: Sequence[Mapping[str, Any]], present: Sequence[PurchaseOrderLine]
) -> list[Line]:
    """Checked and as they are stored. What has been received stays as it is."""
    ids = [line["id"] for line in lines if line["id"] is not None]
    if len(set(ids)) < len(ids):
        raise wrong("lines")
    held = await _held(db, [line["item_id"] for line in lines])
    known = {line.id for line in present}
    settled: list[Line] = []
    for line in lines:
        item = held.get(line["item_id"])
        unit_id = item.unit_id if item else line["unit_id"]
        if unit_id is None:
            raise wrong("lines", "unknown_unit")
        own_unit = {} if line["vendor_unit"] else {"conversion": Decimal(1)}
        # somebody may keep a line that somebody else has removed meanwhile
        line_id = line["id"] if line["id"] in known else None
        whole = {**line, **own_unit, "id": line_id, "unit_id": unit_id}
        if not _pieces(whole["quantity"], whole["conversion"]):
            raise wrong("lines")
        settled.append(whole)
    after = {line["id"]: line for line in settled}
    for line in present:
        if line.received_at is not None:
            same = after.get(line.id)
            if same is None or _contents([same]) != _contents([vars(line)]):
                raise AppError(409, "line_received", "error.line_received", ["lines"])
    return settled


def _contents(lines: Sequence[Mapping[str, Any]]) -> list[list[Any]]:
    return [[line[name] for name in _LINE_FIELDS] for line in lines]


def _check_complete(view: OrderView) -> None:
    """What the vendor and the stock have to know (AC-PUR-16, FR-PUR-03)."""
    if not view.lines or any(one.line.price is None for one in view.lines):
        raise AppError(409, "prices_missing", "error.prices_missing", ["lines"])
    if view.order.exchange_rate is None:
        raise AppError(409, "rate_missing", "error.rate_missing", ["exchange_rate"])
    if any(view.day(one.line) is None for one in view.lines):
        raise AppError(409, "day_missing", "error.day_missing", ["expected_on"])
    drafts = {f"{i.code} {i.name}" for one in view.lines if (i := one.item) and i.state == "draft"}
    if drafts:
        names = {"names": ", ".join(sorted(drafts))}
        raise AppError(409, "items_are_drafts", "error.items_are_drafts", ["lines"], names)


# ---- the goods that are expected


async def _lot_numbers(database: Database, count: int) -> Iterator[str]:
    """Taken before the transaction that uses them (A-02)."""
    return iter([await take_number(database, "lot", inventory.lot_has_code) for _ in range(count)])


def _next(codes: Iterator[str]) -> str:
    code = next(codes, None)
    if code is None:  # there are more lines than a moment ago
        raise AppError(409, "conflict", "error.conflict")
    return code


async def _follow_lines(db: AsyncSession, view: OrderView, codes: Iterator[str]) -> set[uuid.UUID]:
    """The expected lots of an ordered order are what its open lines say. The orders of customers
    that lose goods by it."""
    losers: set[uuid.UUID] = set()
    for one in view.lines:
        line, day = one.line, view.day(one.line)
        if not one.is_open:
            continue
        if one.is_stocked and one.item is not None and day is not None:
            cost = exact.rounded(view.cost(one), 6)
            coming = expected.Coming(one.pieces, cost, day)
            if line.lot_id is not None:
                losers |= await expected.change(db, line.lot_id, coming)
            else:
                line.lot_id = await expected.expect(
                    db, _next(codes), one.item.id, one.item.unit_id, coming, utcnow()
                )
        elif line.lot_id is not None:
            losers |= await expected.forget(db, line.lot_id)
            line.lot_id = None
    await db.flush()
    return losers


def _items_of(view: OrderView) -> set[uuid.UUID]:
    return {one.line.item_id for one in view.lines if one.line.item_id}


async def _open(
    db: AsyncSession,
    order_id: uuid.UUID,
    version: int,
    *statuses: str,
    also: Collection[uuid.UUID | None] = (),
) -> OrderView:
    """Locked after the goods of its items and of `also`, not deleted, in one of these states."""
    used = {*_items_of(await _view(db, order_id)), *(one for one in also if one is not None)}
    await inventory.lock_items(db, used)
    if used:
        await items.hold_items(db, used)
    view = await _view(db, order_id, lock=True)
    if view.order.deleted_at is not None:
        raise AppError(409, "record_deleted", "error.record_deleted")
    await check_version(db, "purchase_order", view.order, version)
    if view.order.status not in statuses:
        raise _wrong_status()
    return view


def _finish(view: OrderView) -> None:
    """An ordered one of which nothing is to come any more."""
    if view.lines and all(not one.is_open for one in view.lines):
        view.order.status = "received"


async def _summed(db: AsyncSession, order_id: uuid.UUID) -> OrderView:
    """As it is now; the list shows its sum."""
    await db.flush()
    view = await _view(db, order_id)
    view.order.gross = view.gross
    await db.flush()
    return view


async def _saved(db: AsyncSession, view: OrderView, before: Mapping[str, Any]) -> OrderView:
    after = await _summed(db, view.order.id)
    if differences := changed(before, _in_words(after)):
        own.touch(after.order)  # the lines belong to it
        label = _label(after.order, after.vendor)
        await record(db, "update", "purchase_order", after.order.id, label, _hidden(differences))
    return after


# ---- writing


async def list_managers(database: Database) -> list[identity.MemberName]:
    async with database.begin() as db:
        return await identity.member_names(db)


async def _check_manager(
    db: AsyncSession, manager_id: uuid.UUID | None, before: uuid.UUID | None
) -> None:
    """Only active members get more; who has something already keeps it."""
    if manager_id is None or manager_id == before:
        return
    member = await identity.member_name(db, manager_id)
    if member is None or not member.active:
        raise wrong("manager_id")


async def hold_vendor(db: AsyncSession, vendor_id: uuid.UUID) -> Vendor:
    """Nobody deletes it until the end of the transaction."""
    vendor = await repository.vendor_by_id(db, vendor_id, lock=True)
    if vendor is None:
        raise wrong("vendor_id")
    if vendor.deleted_at is not None:
        raise uses_deleted([f"{vendor.code} {vendor.name}"])
    return vendor


async def begin(
    db: AsyncSession,
    code: str,
    vendor: Vendor,
    manager_id: uuid.UUID | None,
    lines: Sequence[Line],
) -> OrderView:
    """A new order with what the vendor says; the vendor and the items of the lines are held."""
    defaults = await settings.company_settings(db)
    order = PurchaseOrder(
        code=code,
        vendor_id=vendor.id,
        status="new",
        manager_id=manager_id,
        currency=vendor.currency,
        exchange_rate=(await settings.rates(db)).get(vendor.currency),
        tax_rate=defaults.tax_rate if vendor.country == "TH" else Decimal(0),
        discount=Decimal(0),
        fees=Decimal(0),
    )
    db.add(order)
    await db.flush()
    await own.save_lines(db, order.id, lines)
    view = await _summed(db, order.id)
    content = {k: (None, v) for k, v in _in_words(view).items() if v is not None}
    label = _label(order, vendor)
    await record(db, "create", "purchase_order", order.id, label, _hidden(content))
    return view


async def create(
    database: Database, sent: Submission, vendor_id: uuid.UUID, manager_id: uuid.UUID | None
) -> OrderView:
    """A new one without lines, with what the vendor says."""
    code = await take_number(database, "purchase_order", own.order_has_code)
    try:
        async with database.begin() as db:
            if (earlier := await earlier_result(db, sent)) is not None:
                return await _view(db, earlier)
            vendor = await hold_vendor(db, vendor_id)
            view = await begin(db, code, vendor, manager_id, [])
            await remember(db, sent, view.order.id)
            return view
    except IntegrityError as error:
        raise refusal(error) from None


async def update(
    database: Database, order_id: uuid.UUID, version: int, values: dict[str, Any]
) -> OrderView:
    """`values` has only what changes; `lines` are all of them. What is expected follows."""
    lines = values.pop("lines", None)
    # as many as there may be lines without a lot; numbers may have gaps
    new = [one for one in lines or () if one["item_id"] is not None]
    present = await get(database, order_id)
    had = {one.line.id: one.line.item_id for one in present.lines if one.line.lot_id}
    count = sum(1 for one in new if had.get(one["id"]) != one["item_id"])
    codes = await _lot_numbers(database, count if present.order.status == "ordered" else 0)
    try:
        async with database.begin() as db:
            also = [line["item_id"] for line in lines or ()]
            view = await _open(db, order_id, version, "new", "ordered", also=also)
            order, before, used = view.order, _in_words(view), _items_of(view)
            if "manager_id" in values:
                await _check_manager(db, values["manager_id"], order.manager_id)
            costs = {name: values[name] for name in _COSTING if name in values}
            received = any(not one.is_open for one in view.lines)
            if received and any(getattr(order, name) != value for name, value in costs.items()):
                raise AppError(409, "partly_received", "error.partly_received", sorted(costs))
            for name, value in values.items():
                setattr(order, name, value)
            losers: set[uuid.UUID] = set()
            if lines is not None:
                rows = [one.line for one in view.lines]
                settled = await _settled(db, lines, rows)
                # the same content is no change, whichever IDs came with it
                if _contents(settled) != _contents([vars(one) for one in rows]):
                    after = {line["id"]: line["item_id"] for line in settled}
                    for row in rows:
                        gone = row.item_id != after.get(row.id)
                        if row.lot_id and row.received_at is None and gone:
                            losers |= await expected.forget(db, row.lot_id)
                            row.lot_id = None
                    await db.flush()
                    await own.save_lines(db, order_id, settled, rows)
            await db.flush()
            if order.status == "ordered":
                view = await _view(db, order_id)
                _check_complete(view)
                losers |= await _follow_lines(db, view, codes)
                _finish(view)
                await expected.settle(db, used | _items_of(view), losers)
            return await _saved(db, view, before)
    except IntegrityError as error:
        raise refusal(error) from None


async def place(database: Database, order_id: uuid.UUID, version: int) -> OrderView:
    """It has been ordered: its goods are expected from now on."""
    present = await get(database, order_id)
    codes = await _lot_numbers(database, sum(1 for one in present.lines if one.is_stocked))
    try:
        async with database.begin() as db:
            view = await _open(db, order_id, version, "new")
            before = _in_words(view)
            _check_complete(view)
            await _held(db, _items_of(view))
            view.order.status, view.order.ordered_on = "ordered", local_today()
            view.order.document = await _sides(db, view)
            await _follow_lines(db, view, codes)
            await expected.settle(db, _items_of(view), ())
            return await _saved(db, view, before)
    except IntegrityError as error:
        raise refusal(error) from None


async def _forget_all(db: AsyncSession, view: OrderView) -> None:
    """Refused when something has come or somebody counts on it (AC-PUR-08)."""
    if any(not one.is_open for one in view.lines):
        raise AppError(409, "partly_received", "error.partly_received")
    lots = {one.line.lot_id for one in view.lines if one.line.lot_id}
    if names := await expected.booked_for(db, lots):
        raise in_use(names)
    for one in view.lines:
        if one.line.lot_id is not None:
            await expected.forget(db, one.line.lot_id)
            one.line.lot_id = None


async def reopen(database: Database, order_id: uuid.UUID, version: int) -> OrderView:
    """It was not ordered after all."""
    async with database.begin() as db:
        view = await _open(db, order_id, version, "ordered")
        before = _in_words(view)
        await _forget_all(db, view)
        view.order.status, view.order.ordered_on = "new", None
        view.order.document = None
        return await _saved(db, view, before)


async def cancel(database: Database, order_id: uuid.UUID, version: int) -> OrderView:
    async with database.begin() as db:
        view = await _open(db, order_id, version, "ordered")
        before = _in_words(view)
        await _forget_all(db, view)
        view.order.status = "canceled"
        return await _saved(db, view, before)


async def delete(database: Database, order_id: uuid.UUID, version: int) -> None:
    async with database.begin() as db:
        view = await _open(db, order_id, version, "new")
        view.order.deleted_at = utcnow()
        await record(db, "delete", "purchase_order", order_id, _label(view.order, view.vendor))


async def restore(database: Database, order_id: uuid.UUID, version: int) -> OrderView:
    async with database.begin() as db:
        view = await _view(db, order_id)
        vendor = await repository.vendor_by_id(db, view.vendor.id, lock=True)
        assert vendor is not None  # rows of vendors stay
        used = _items_of(view)
        held = await items.hold_items(db, used) if used else {}
        view = await _view(db, order_id, lock=True)
        await check_version(db, "purchase_order", view.order, version)
        if view.order.deleted_at is None:
            return view
        gone = [f"{one.code} {one.name}" for one in [vendor, *held.values()] if one.deleted_at]
        if gone:
            raise uses_deleted(gone)
        view.order.deleted_at = None
        await record(db, "restore", "purchase_order", order_id, _label(view.order, vendor))
        return view


# ---- on paper


async def _sides(db: AsyncSession, view: OrderView) -> dict[str, Any]:
    vendor = view.vendor
    return {
        "seller": await settings.letterhead(db),
        "buyer": {
            "name": vendor.name,
            "other_name": vendor.other_name,
            "tax_id": vendor.tax_id,
            "branch_code": vendor.branch_code,
            "address": paper.address(
                vendor.address_line1,
                vendor.address_line2,
                district=vendor.district,
                province=vendor.province,
                postcode=vendor.postcode,
                country=vendor.country,
            ),
        },
        **paper.kept_names(
            view.order.manager_id,
            view.manager_name,
            {one.line.unit_id: one.unit_name for one in view.lines},
        ),
        "language": "th" if vendor.country == "TH" else "en",
        "payment": [vendor.payment_days, vendor.payment_from],
    }


async def document(
    database: Database, order_id: uuid.UUID, language: Literal["th", "en"] | None
) -> tuple[str, bytes]:
    """(name of the file, PDF) for the vendor (FR-DOC-10). `language`: else that of its country."""
    async with database.begin() as db:
        view = await _view(db, order_id)
        sides = view.order.document or await _sides(db, view)
        logo = await settings.logo_of(db, sides["seller"])
    order = view.order
    spoken: str = language or sides["language"]
    dated = order.ordered_on or local_today()
    days, start = sides["payment"]
    # What was ordered, also when more has come.
    lines = [(one, one.line.ordered_quantity or one.line.quantity) for one in view.lines]
    amounts, sums, _ = calculate(
        currency=order.currency,
        discount=order.discount,
        tax_rate=order.tax_rate,
        fees=order.fees,
        lines=[{"quantity": quantity, "price": one.line.price} for one, quantity in lines],
    )
    several = any(one.line.expected_on not in (None, order.expected_on) for one in view.lines)
    content = paper.Content(
        kind="purchase",
        number=None,
        is_draft=order.status == "new",
        is_canceled=order.status == "canceled",
        language=spoken,
        currency=order.currency,
        tax_rate=order.tax_rate,
        discount=order.discount,
        dated=dated,
        valid_until=None,
        reference=order.vendor_reference,
        deliver_on=None if several else order.expected_on,
        payment_days=days,
        payment_from=start,
        contact_name=None,
        delivery=None,
        notes=order.notes,
        lines=[
            paper.Line(
                one.line.description,
                one.line.vendor_unit or sides["units"].get(str(one.line.unit_id), one.unit_name),
                Decimal(0),
                [paper.Offer(quantity, one.line.price, amount)],
                part_no=one.line.vendor_part_no,
                day=view.day(one.line) if several else None,
            )
            for (one, quantity), amount in zip(lines, amounts, strict=True)
        ],
        sums=sums,
        fees=order.fees,
    )
    manager = paper.manager_in(sides, order.manager_id, view.manager_name)
    made = await pdf.document(
        content,
        {**sides, "code": order.code, "manager": manager},
        logo,
        title=f"{order.code} {sides['buyer']['name']}",
        made_at=datetime.combine(dated, time(), ZONE),
        identifier=order.id.hex + spoken,
    )
    return f"{paper.file_name(order.code, 'purchase-order')}.pdf", made


# ---- receiving


@dataclass(frozen=True)
class Arrived:
    line_id: uuid.UUID
    quantity: Decimal  # in the unit of the line
    location_id: uuid.UUID | None


def _moment(day: date | None) -> datetime:
    """Goods of an earlier day count from its beginning."""
    if day is None or day == local_today():
        return utcnow()
    if day > local_today():
        raise wrong("received_on", "in_future")
    if day.year < 1900:  # a slip, like 0026
        raise wrong("received_on")
    return datetime.combine(day, time(), ZONE).astimezone(UTC)


async def receive(
    database: Database,
    order_id: uuid.UUID,
    version: int,
    arrivals: Sequence[Arrived],
    received_on: date | None,
) -> OrderView:
    """All or a part of each line (BR-PUR-005)."""
    try:
        return await _receive(database, order_id, version, arrivals, received_on)
    except IntegrityError as error:
        raise refusal(error) from None


async def _receive(
    database: Database,
    order_id: uuid.UUID,
    version: int,
    arrivals: Sequence[Arrived],
    received_on: date | None,
) -> OrderView:
    moment = _moment(received_on)
    came = {one.line_id: one for one in arrivals}
    if not came or len(came) < len(arrivals):
        raise wrong("lines")
    present = {one.line.id: one for one in (await get(database, order_id)).lines}
    parts = (one for one in arrivals if (line := present.get(one.line_id)) and line.is_stocked)
    codes = await _lot_numbers(
        database, sum(1 for one in parts if one.quantity < present[one.line_id].line.quantity)
    )
    async with database.begin() as db:
        view = await _open(db, order_id, version, "ordered")
        before = _in_words(view)
        open_ = {one.line.id: one for one in view.lines if one.is_open}
        if not open_.keys() >= came.keys():
            raise wrong("lines")
        lots: dict[uuid.UUID, tuple[uuid.UUID, bool, uuid.UUID | None]] = {}
        for line_id, arrived in came.items():
            line = open_[line_id].line
            if open_[line_id].is_stocked and arrived.location_id is None:
                raise wrong("location_id")
            if not _pieces(arrived.quantity, line.conversion):
                raise wrong("quantity")
            partly = arrived.quantity < line.quantity
            there = line
            if arrived.quantity > line.quantity:  # perhaps a slip, which is undone later
                line.ordered_quantity = line.quantity
            if partly:  # what has come becomes a line of its own, before the rest
                there = PurchaseOrderLine(
                    order_id=order_id,
                    place=line.place,
                    **{name: getattr(line, name) for name in _LINE_FIELDS},
                )
                line.quantity -= arrived.quantity
                db.add(there)
            there.quantity, there.received_at = arrived.quantity, moment
            await db.flush()
            if line.lot_id is not None:
                lots[there.id] = (line.lot_id, partly, arrived.location_id)
        view = await _view(db, order_id)  # what it costs depends on what has come
        for one in view.lines:
            if one.line.id not in lots:
                continue
            lot_id, partly, location_id = lots[one.line.id]
            assert location_id is not None  # checked above
            cost = view.cost(one)
            arrival = expected.Arrival(
                quantity=one.pieces,
                unit_cost=exact.rounded(cost, 6),
                value=exact.rounded(exact.multiply(cost, one.pieces), 2),
                location_id=location_id,
                received_at=moment,
            )
            code = _next(codes) if partly else None
            document_ = ("purchase_order", order_id)
            one.line.lot_id = await expected.arrive(db, lot_id, arrival, document_, code)
        losers = await _follow_lines(db, view, iter(()))
        _finish(view)
        await expected.settle(db, _items_of(view), losers)
        return await _saved(db, view, before)


async def undo_receipt(
    database: Database, order_id: uuid.UUID, line_id: uuid.UUID, version: int
) -> OrderView:
    async with database.begin() as db:
        view = await _open(db, order_id, version, "ordered", "received")
        before = _in_words(view)
        one = next((one for one in view.lines if one.line.id == line_id), None)
        if one is None:
            raise not_found()
        day = view.day(one.line)
        if one.is_open or day is None:
            raise _wrong_status()
        if one.line.lot_id is not None:
            document_ = ("purchase_order", order_id)
            await expected.take_back(db, one.line.lot_id, day, document_)
        one.line.received_at = None
        if one.line.ordered_quantity is not None:  # more has come than was ordered
            one.line.quantity, one.line.ordered_quantity = one.line.ordered_quantity, None
        view.order.status = "ordered"
        await db.flush()
        view = await _view(db, order_id)
        losers = await _follow_lines(db, view, iter(()))
        await expected.settle(db, _items_of(view), losers)
        return await _saved(db, view, before)


async def close_line(
    database: Database, order_id: uuid.UUID, line_id: uuid.UUID, version: int
) -> OrderView:
    """The rest will not come (AC-PUR-23)."""
    async with database.begin() as db:
        view = await _open(db, order_id, version, "ordered")
        before, used = _in_words(view), _items_of(view)
        one = next((one for one in view.lines if one.line.id == line_id), None)
        if one is None:
            raise not_found()
        if not one.is_open or all(other.is_open for other in view.lines):
            raise _wrong_status()  # nothing has come: then the order is canceled
        losers: set[uuid.UUID] = set()
        if one.line.lot_id is not None:
            losers = await expected.forget(db, one.line.lot_id)
        await db.delete(one.line)
        await db.flush()
        view = await _view(db, order_id)
        losers |= await _follow_lines(db, view, iter(()))
        _finish(view)
        await expected.settle(db, used, losers)
        return await _saved(db, view, before)


def refusal(error: IntegrityError) -> Exception:
    match broken_constraint(error):
        case "uq_purchase_order_tenant_id_code":
            return AppError(409, "number_taken", "error.number_taken", ["code"])
        case "uq_lot_tenant_id_code":
            return AppError(409, "conflict", "error.conflict")
        case "fk_purchase_order_tenant_id_manager_id":  # removed in this moment
            return wrong("manager_id")
        case "fk_purchase_order_line_tenant_id_unit_id":
            return wrong("lines", "unknown_unit")
        case _:
            return error


# ---- sums of what is being typed


def calculate(
    *,
    currency: str,
    discount: Decimal,
    tax_rate: Decimal,
    fees: Decimal,
    lines: Sequence[Mapping[str, Any]],
) -> tuple[list[Decimal | None], sales.Sums | None, Decimal | None]:
    """(amount of each line, sums, total with the fees)"""
    decimals = sales.decimals_of(currency)
    amounts = [
        None
        if one["price"] is None
        else sales.line_sum(one["quantity"], one["price"], Decimal(0), decimals)
        for one in lines
    ]
    known = [amount for amount in amounts if amount is not None]
    if not amounts or len(known) < len(amounts):
        return amounts, None, None
    sums = sums_of(currency, known, discount, tax_rate)
    return amounts, sums, sums.gross + fees
