"""Customer orders: what a customer has confirmed to want (FR-SAL).

Locks are taken in one order: customer, items, quotation, order. A line gets its BOM when the order
is confirmed, and keeps that version while the BOM goes on changing.
"""

import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.access import not_found
from app.core.action_log import Changes, changed, record
from app.core.clock import local_today, utcnow
from app.core.db import broken_constraint
from app.core.errors import AppError, uses_deleted, wrong
from app.core.fields import plain
from app.core.lists import ListQuery
from app.core.numbers import take_number
from app.core.once import Submission, earlier_result, remember
from app.core.versions import check_version
from app.domain import sales
from app.modules.crm import inquiries, quotations, repository
from app.modules.crm import order_repository as own
from app.modules.crm.managers import check_manager
from app.modules.crm.models import Customer, CustomerAddress, CustomerOrder, CustomerOrderLine
from app.modules.identity import service as identity
from app.modules.items import service as items
from app.modules.items.service import Item
from app.modules.recipes import service as recipes
from app.modules.settings import service as settings

type Database = async_sessionmaker[AsyncSession]
type Line = dict[str, Any]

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


@dataclass(frozen=True)
class LineView:
    line: CustomerOrderLine
    item: Item | None
    unit_name: str
    bom: recipes.BomInUse | None = None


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


@dataclass(frozen=True)
class OrderFilter:
    status: str | None = None  # None: all but the canceled ones
    manager_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    quotation_id: uuid.UUID | None = None
    deleted: bool = False


def is_overdue(order: CustomerOrder) -> bool:
    day = order.deliver_on
    return order.status != "canceled" and day is not None and day < local_today()


def _label(order: CustomerOrder, customer: Customer) -> str:
    return f"{order.code} {customer.name}"


def _wrong_status() -> AppError:
    return AppError(409, "wrong_status", "error.wrong_status")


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
        CustomerOrder.status == wanted.status
        if wanted.status
        else CustomerOrder.status != "canceled",
    ]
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
    listed = [ListedOrder(o, c, names.get(o.manager_id or o.id)) for o, c in rows]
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
    lines = [
        LineView(line, item, unit, boms.get(line.bom_id) if line.bom_id else None)
        for line, item, unit in rows
    ]
    return OrderView(order, customer, quotation_code, manager.name if manager else None, lines)


def _in_words(view: OrderView) -> dict[str, Any]:
    """An order as the action log shows it. `prices` tells only that they have changed: not
    everybody who sees orders may see them (BR-GEN-016)."""
    order = view.order
    state = {name: getattr(order, name) for name in _FIELDS}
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

    return state | {
        "customer": f"{view.customer.code} {view.customer.name}",
        "quotation": view.quotation_code,
        "manager": view.manager_name,
        "lines": "; ".join(words(one) for one in view.lines) or None,
        "prices": "; ".join(price(one) for one in view.lines) or None,
    }


def _hidden(changes: Changes) -> dict[str, tuple[Any, Any] | None]:
    return {name: None if name == "prices" else both for name, both in changes.items()}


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
    db: AsyncSession, lines: Sequence[Mapping[str, Any]], present: Sequence[CustomerOrderLine]
) -> list[Line]:
    """Checked and as they are stored."""
    ids = [line["id"] for line in lines if line["id"] is not None]
    if len(set(ids)) < len(ids):
        raise wrong("lines")
    held = await _held(db, [line["item_id"] for line in lines])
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


async def _fix_boms(db: AsyncSession, view: OrderView, *, quoted: bool = True) -> None:
    """For lines without one: that of the quotation, or else the present one of the product."""
    order = view.order
    made = [
        (one.line, one.item)
        for one in view.lines
        if one.item and one.item.source == "made" and one.line.bom_id is None
    ]
    if not made:
        return
    offered: dict[uuid.UUID, tuple[uuid.UUID, int]] = {}
    if quoted and order.quotation_id and order.quotation_number:
        offered = await own.quoted_boms(db, order.quotation_id, order.quotation_number)
    alive = await recipes.boms_in_use(db, {bom_id for bom_id, _ in offered.values()})
    first = await recipes.first_boms(db, {item.id for _, item in made})
    for line, item in made:
        found = offered.get(item.id)
        if found is None or alive[found[0]].deleted:
            found = first.get(item.id)
        if found is not None:
            line.bom_id, line.bom_revision = found


# ---- writing


async def _beginning(db: AsyncSession, customer: Customer) -> dict[str, Any]:
    """What an order for this customer starts with, as a quotation does (FR-INQ-08)."""
    defaults = await settings.company_settings(db)
    addresses = await repository.parts_of(db, CustomerAddress, customer.id)
    preferred = [one for kind in ("shipping", "billing") for one in addresses if one.kind == kind]
    chosen = next((one for one in preferred if one.is_default), None)
    return {
        "currency": customer.currency,
        "language": customer.language,
        "tax_rate": defaults.tax_rate if customer.country == "TH" else Decimal(0),
        "discount": customer.discount or Decimal(0),
        "payment_days": customer.payment_days,
        "payment_from": customer.payment_from,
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
            await check_manager(db, values["manager_id"], values["manager_id"])
            order = CustomerOrder(code=code, status="draft", **values)
            db.add(order)
            await db.flush()
            await remember(db, sent, order.id)
            await own.save_lines(db, order.id, [{**line, "id": None} for line in lines])
            view = await _summed(db, order.id)
            content = {k: (None, v) for k, v in _in_words(view).items() if v is not None}
            label = _label(order, view.customer)
            await record(db, "create", "customer_order", order.id, label, _hidden(content))
            return view
    except IntegrityError as error:
        raise _refusal(error) from None


async def _from_quotation(
    db: AsyncSession, quotation_id: uuid.UUID
) -> tuple[dict[str, Any], list[Line]]:
    """AC-SAL-19"""
    view = await quotations.view(db, quotation_id)
    customer = await _customer(db, view.customer.id)
    used = [one.line.item_id for one in view.current.lines]
    await _held(db, used)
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
    customer = await _customer(db, view.customer.id)
    await _held(db, [one.line.item_id for one in view.lines])
    values = {name: getattr(view.order, name) for name in _TERMS}
    fields = [name for name in _LINE_FIELDS if name != "deliver_on"]
    lines = [{name: getattr(one.line, name) for name in fields} for one in view.lines]
    return {**values, "customer_id": customer.id}, [{**one, "deliver_on": None} for one in lines]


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
) -> OrderView:
    """Locked after its items and those of `also`, not deleted, and in one of these states."""
    found = await _view(db, order_id)
    used = {one.line.item_id for one in found.lines} | set(also)
    if wanted := {one for one in used if one is not None}:
        await items.hold_items(db, wanted)
    view = await _view(db, order_id, lock=True)
    if view.order.deleted_at is not None:
        raise AppError(409, "record_deleted", "error.record_deleted")
    await check_version(db, "customer_order", view.order, version)
    if view.order.status not in statuses:
        raise _wrong_status()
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
            view = await _open(db, order_id, version, "draft", "confirmed", also=also)
            order, before = view.order, _in_words(view)
            if "manager_id" in values:
                await check_manager(db, values["manager_id"], order.manager_id)
            for name, value in values.items():
                setattr(order, name, value)
            if lines is not None:
                present = [one.line for one in view.lines]
                settled = await _settled(db, lines, present)
                # the same content is no change, whichever IDs came with it
                if _contents(settled) != _contents([vars(one) for one in present]):
                    await own.save_lines(db, order_id, settled, present)
                    if order.status == "confirmed":
                        view = await _view(db, order_id)
                        _check_complete(view)
                        await _fix_boms(db, view)
            return await _saved(db, view, before)
    except IntegrityError as error:
        raise _refusal(error) from None


async def confirm(database: Database, order_id: uuid.UUID, version: int) -> OrderView:
    async with database.begin() as db:
        view = await _open(db, order_id, version, "draft")
        before = _in_words(view)
        _check_complete(view)
        await _held(db, [one.line.item_id for one in view.lines])
        await _fix_boms(db, view)
        view.order.status, view.order.confirmed_at = "confirmed", utcnow()
        return await _saved(db, view, before)


async def reopen(database: Database, order_id: uuid.UUID, version: int) -> OrderView:
    """A draft again, which gets its BOMs when it is confirmed the next time."""
    async with database.begin() as db:
        view = await _open(db, order_id, version, "confirmed")
        before = _in_words(view)
        for one in view.lines:
            one.line.bom_id = one.line.bom_revision = None
        view.order.status, view.order.confirmed_at = "draft", None
        return await _saved(db, view, before)


async def use_current_boms(database: Database, order_id: uuid.UUID, version: int) -> OrderView:
    """AC-SAL-35: somebody has decided that the order gets what the BOMs say now."""
    async with database.begin() as db:
        view = await _open(db, order_id, version, "confirmed")
        before = _in_words(view)
        for one in view.lines:
            one.line.bom_id = one.line.bom_revision = None
        await _fix_boms(db, view, quoted=False)
        return await _saved(db, view, before)


async def cancel(database: Database, order_id: uuid.UUID, version: int) -> OrderView:
    async with database.begin() as db:
        view = await _open(db, order_id, version, "confirmed")
        before = _in_words(view)
        view.order.status = "canceled"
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
