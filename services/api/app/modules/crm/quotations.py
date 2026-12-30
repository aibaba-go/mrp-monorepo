"""Quotations: what was offered, in versions (FR-INQ-08 to 15).

The version with the highest number is the current one. Only a draft can be changed; what was sent
stays as it was, with the costs of that day. Locks are taken in one order: customer, items,
inquiry, quotation.
"""

import re
import uuid
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.access import not_found
from app.core.action_log import changed, record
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
from app.modules.costing import service as costing
from app.modules.crm import inquiries, order_repository, repository
from app.modules.crm import quotation_document as paper
from app.modules.crm.managers import check_manager
from app.modules.crm.models import (
    Customer,
    CustomerAddress,
    CustomerOrder,
    Inquiry,
    Quotation,
    QuotationLine,
    QuotationPrice,
    QuotationVersion,
)
from app.modules.identity import service as identity
from app.modules.items import service as items
from app.modules.items.service import Item
from app.modules.settings import service as settings

type Database = async_sessionmaker[AsyncSession]

_HEAD = ("code", "title", "manager_id")
# What a version says besides its lines; a new version begins with it.
_TERMS = (
    "currency",
    "language",
    "tax_rate",
    "discount",
    "valid_until",
    "payment_days",
    "payment_from",
    "contact_name",
    "delivery",
    "notes",
)
MOST_LINES = 100


@dataclass(frozen=True)
class LineView:
    line: QuotationLine
    item: Item | None
    unit_name: str
    prices: list[QuotationPrice]


@dataclass(frozen=True)
class VersionView:
    version: QuotationVersion
    lines: list[LineView]

    def amount(self, line: LineView, price: QuotationPrice) -> Decimal | None:
        if price.price is None:
            return None
        decimals = sales.decimals_of(self.version.currency)
        return sales.line_sum(price.quantity, price.price, line.line.discount, decimals)

    def margin(self, line: LineView, price: QuotationPrice) -> Decimal | None:
        rate = self.version.exchange_rate
        if price.price is None or price.unit_cost is None or not price.cost_complete or not rate:
            return None
        discounts = (line.line.discount, self.version.discount)
        return sales.margin(price.price, *discounts, rate, price.unit_cost)

    @property
    def sums(self) -> sales.Sums | None:
        """Only when it is clear which quantity of each line is meant (FR-INQ-10)."""
        return self.sums_of(lambda line: [p for p in line.prices if p.chosen] or line.prices)

    def sums_of(self, counts: Callable[[LineView], list[QuotationPrice]]) -> sales.Sums | None:
        amounts: list[Decimal] = []
        for line in self.lines:
            counted = counts(line)
            amount = self.amount(line, counted[0]) if len(counted) == 1 else None
            if amount is None:
                return None
            amounts.append(amount)
        if not amounts:
            return None
        version = self.version
        decimals = sales.decimals_of(version.currency)
        return sales.document(amounts, version.discount, version.tax_rate, decimals)

    @property
    def is_expired(self) -> bool:
        return is_expired(self.version)


def is_expired(version: QuotationVersion) -> bool:
    day = version.valid_until
    return version.status == "sent" and day is not None and day < local_today()


@dataclass(frozen=True)
class QuotationView:
    quotation: Quotation
    customer: Customer
    inquiry: Inquiry | None
    manager_name: str | None
    current: VersionView
    versions: Sequence[QuotationVersion] = ()  # all of them, the newest first


@dataclass(frozen=True)
class ListedQuotation:
    quotation: Quotation
    customer: Customer
    version: QuotationVersion
    manager_name: str | None


@dataclass(frozen=True)
class QuotationFilter:
    status: str | None = None
    manager_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    inquiry_id: uuid.UUID | None = None
    deleted: bool = False


def _label(quotation: Quotation) -> str:
    return f"{quotation.code} {quotation.title}"


# ---- who uses what


async def users_of(
    db: AsyncSession, condition: ColumnElement[bool], *, deleted: bool = False
) -> list[str]:
    """The quotations that keep something from being deleted."""
    found = await repository.quotations_where(db, condition, limit=11, deleted=deleted)
    return [_label(quotation) for quotation in found]


async def users_of_customer(db: AsyncSession, customer_id: uuid.UUID) -> list[str]:
    return await users_of(db, Quotation.customer_id == customer_id)


async def users_of_item(db: AsyncSession, item_id: uuid.UUID) -> list[str]:
    return await users_of(db, repository.offers(QuotationLine.item_id == item_id))


async def users_of_unit(db: AsyncSession, unit_id: uuid.UUID) -> tuple[list[str], list[str]]:
    """(present, deleted) ones"""
    uses = repository.offers(QuotationLine.unit_id == unit_id)
    return await users_of(db, uses), await users_of(db, uses, deleted=True)


# ---- reading


async def list_page(
    database: Database, query: ListQuery, wanted: QuotationFilter
) -> tuple[list[ListedQuotation], int, bool]:
    conditions: list[ColumnElement[bool]] = [
        Quotation.deleted_at.is_not(None) if wanted.deleted else Quotation.deleted_at.is_(None)
    ]
    if wanted.status is not None:
        conditions.append(QuotationVersion.status == wanted.status)
    for column, value in (
        (Quotation.manager_id, wanted.manager_id),
        (Quotation.customer_id, wanted.customer_id),
        (Quotation.inquiry_id, wanted.inquiry_id),
    ):
        if value is not None:
            conditions.append(column == value)
    async with database.begin() as db:
        rows, total, more = await repository.list_quotations(db, conditions, query)
        names = {member.id: member.name for member in await identity.member_names(db)}
    listed = [ListedQuotation(q, c, v, names.get(q.manager_id or q.id)) for q, c, v in rows]
    return listed, total, more


async def get(database: Database, quotation_id: uuid.UUID) -> QuotationView:
    async with database.begin() as db:
        return await _view(db, quotation_id)


async def get_version(database: Database, quotation_id: uuid.UUID, number: int) -> VersionView:
    async with database.begin() as db:
        versions = await repository.versions_of(db, quotation_id)
        found = next((one for one in versions if one.number == number), None)
        if found is None:
            raise not_found()
        return await _version(db, found)


async def _version(db: AsyncSession, version: QuotationVersion) -> VersionView:
    rows = await repository.quotation_lines(db, version.id)
    prices = await repository.prices_of(db, [line.id for line, _, _ in rows])
    return VersionView(
        version, [LineView(line, item, unit, prices[line.id]) for line, item, unit in rows]
    )


async def _view(db: AsyncSession, quotation_id: uuid.UUID, *, lock: bool = False) -> QuotationView:
    row = await repository.quotation_by_id(db, quotation_id, lock=lock)
    if row is None:
        raise not_found()
    quotation, customer, inquiry = row
    manager_id = quotation.manager_id
    manager = await identity.member_name(db, manager_id) if manager_id else None
    versions = await repository.versions_of(db, quotation_id)
    current = await _version(db, versions[0])
    name = manager.name if manager else None
    return QuotationView(quotation, customer, inquiry, name, current, versions)


def _in_words(view: QuotationView) -> dict[str, Any]:
    """A quotation as the action log shows it. Without costs: not everybody may see them."""
    version = view.current.version
    terms = {name: getattr(version, name) for name in _TERMS}
    terms["valid_until"] = version.valid_until.isoformat() if version.valid_until else None
    for name in ("tax_rate", "discount"):
        terms[name] = plain(terms[name])

    def words(line: LineView) -> str:
        item = f" ({line.item.code})" if line.item else ""
        discount = f" −{plain(line.line.discount)}%" if line.line.discount else ""
        offers = " / ".join(
            f"{plain(one.quantity)} × {plain(one.price) if one.price is not None else '?'}"
            for one in line.prices
        )
        return f"{line.line.description}{item}: {offers} {line.unit_name}{discount}"

    return {
        "code": view.quotation.code,
        "title": view.quotation.title,
        "customer": f"{view.customer.code} {view.customer.name}",
        "inquiry": view.inquiry.code if view.inquiry else None,
        "manager": view.manager_name,
        "revision": version.number,
        "status": version.status,
        "reject_reason": version.reject_reason,
        **terms,
        "lines": "; ".join(words(line) for line in view.current.lines) or None,
        "accepted": "; ".join(
            f"{line.line.description}: {plain(one.quantity)} {line.unit_name}"
            for line in view.current.lines
            for one in line.prices
            if one.chosen
        )
        or None,
    }


# ---- drafts


async def _settled_lines(
    db: AsyncSession, lines: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Checked and as they are stored; nobody deletes the items until the end."""
    held = await hold_items(db, [line["item_id"] for line in lines])
    settled: list[dict[str, Any]] = []
    for line in lines:
        prices = sorted(line["prices"], key=lambda one: one["quantity"])
        if len({one["quantity"] for one in prices}) < len(prices):
            raise wrong("lines", "quantity_twice")
        item = held.get(line["item_id"])
        unit_id = item.unit_id if item else line["unit_id"]
        if unit_id is None:
            raise wrong("lines", "unknown_unit")
        settled.append({**line, "prices": prices, "unit_id": unit_id})
    return settled


async def hold_items(db: AsyncSession, ids: Collection[uuid.UUID | None]) -> dict[uuid.UUID, Item]:
    """Those of some lines; nobody deletes them until the end of the transaction."""
    wanted = {one for one in ids if one is not None}
    held = await items.hold_items(db, wanted) if wanted else {}
    if len(held) < len(wanted):
        raise wrong("lines")
    if gone := [f"{i.code} {i.name}" for i in held.values() if i.deleted_at is not None]:
        raise uses_deleted(gone)
    return held


def _contents(view: VersionView) -> list[dict[str, Any]]:
    """The lines, as `_settled_lines` gives them."""
    return [
        {
            "item_id": one.line.item_id,
            "unit_id": one.line.unit_id,
            "description": one.line.description,
            "discount": one.line.discount,
            "prices": [{"quantity": p.quantity, "price": p.price} for p in one.prices],
        }
        for one in view.lines
    ]


async def create(
    database: Database,
    sent: Submission,
    *,
    customer_id: uuid.UUID | None,
    inquiry_id: uuid.UUID | None,
    title: str | None,
    manager_id: uuid.UUID | None,
) -> QuotationView:
    """For an inquiry, whose lines it takes over, or for a customer."""
    code = await take_number(database, "quotation", repository.quotation_has_code)
    try:
        async with database.begin() as db:
            if (earlier := await earlier_result(db, sent)) is not None:
                return await _view(db, earlier)
            asked = await inquiries.view(db, inquiry_id) if inquiry_id else None
            if asked is None and (customer_id is None or title is None):
                raise wrong("title" if customer_id else "customer_id")
            of = asked.customer.id if asked else customer_id
            assert of is not None  # one of them is there
            customer = await inquiries.hold_customer(db, of)
            if customer.deleted_at is not None:
                raise wrong("customer_id")
            await check_manager(db, manager_id)
            lines: list[dict[str, Any]] = []
            if asked:
                held = await hold_items(db, [one.line.item_id for one in asked.lines])
                inquiry = await inquiries.hold(db, asked.inquiry.id)
                if inquiry.deleted_at is not None:
                    raise AppError(409, "record_deleted", "error.record_deleted")
                asked = await inquiries.view(db, asked.inquiry.id)  # as it is now
                lines = [_offered(one, held, customer.currency) for one in asked.lines]
            quotation = Quotation(
                code=code,
                customer_id=customer.id,
                inquiry_id=inquiry_id,
                title=title or (asked.inquiry.title if asked else ""),
                manager_id=manager_id,
                number=1,
            )
            db.add(quotation)
            await db.flush()
            await remember(db, sent, quotation.id)
            defaults = await settings.company_settings(db)
            version = QuotationVersion(
                quotation_id=quotation.id,
                number=1,
                status="draft",
                **terms_for(customer, defaults.tax_rate),
                valid_until=local_today() + timedelta(days=defaults.quotation_days),
                contact_name=asked.inquiry.contact_name if asked else None,
            )
            db.add(version)
            await db.flush()
            await repository.replace_quotation_lines(db, version.id, lines)
            view = await _summed(db, quotation.id)
            content = {k: (None, v) for k, v in _in_words(view).items() if v is not None}
            await record(db, "create", "quotation", quotation.id, _label(quotation), content)
            return view
    except IntegrityError as error:
        raise _refusal(error) from None


def terms_for(customer: Customer, tax_rate: Decimal) -> dict[str, Any]:
    """What a quotation and an order for this customer begin with (FR-INQ-08)."""
    return {
        "currency": customer.currency,
        "language": customer.language,
        "tax_rate": tax_rate if customer.country == "TH" else Decimal(0),
        "discount": customer.discount or Decimal(0),
        "payment_days": customer.payment_days,
        "payment_from": customer.payment_from,
    }


def _offered(
    asked: inquiries.LineView, held: Mapping[uuid.UUID, Item], currency: str
) -> dict[str, Any]:
    """A line of an inquiry as one of a quotation, with the selling price if there is one."""
    line = asked.line
    item = held.get(line.item_id) if line.item_id else None
    known = item is not None and currency == settings.OWN_CURRENCY
    price = item.selling_price if item and known else None
    return {
        "item_id": line.item_id,
        "unit_id": item.unit_id if item else line.unit_id,
        "description": line.requirement,
        "discount": Decimal(0),
        "prices": [{"quantity": quantity, "price": price} for quantity in line.quantities],
    }


async def _summed(db: AsyncSession, quotation_id: uuid.UUID) -> QuotationView:
    """As it is now; the list shows its sum."""
    await db.flush()
    view = await _view(db, quotation_id)
    sums = view.current.sums
    view.current.version.gross = sums.gross if sums else None
    await db.flush()
    return view


async def _open(
    db: AsyncSession, quotation_id: uuid.UUID, version: int, *statuses: str
) -> QuotationView:
    """Locked, not deleted, and in one of these states."""
    row = await repository.quotation_by_id(db, quotation_id)
    if row is not None and row[2] is not None:
        await inquiries.hold(db, row[2].id)
    view = await _view(db, quotation_id, lock=True)
    if view.quotation.deleted_at is not None:
        raise AppError(409, "record_deleted", "error.record_deleted")
    await check_version(db, "quotation", view.quotation, version)
    if statuses and view.current.version.status not in statuses:
        raise wrong_status()
    return view


def wrong_status() -> AppError:
    return AppError(409, "wrong_status", "error.wrong_status")


async def update(
    database: Database, quotation_id: uuid.UUID, version: int, values: dict[str, Any]
) -> QuotationView:
    """`values` has only what changes; `lines` are all of them."""
    lines = values.pop("lines", None)
    try:
        async with database.begin() as db:
            settled = None if lines is None else await _settled_lines(db, lines)
            view = await _open(db, quotation_id, version, "draft")
            quotation, before = view.quotation, _in_words(view)
            if "manager_id" in values:
                await check_manager(db, values["manager_id"], quotation.manager_id)
            for name, value in values.items():
                setattr(quotation if name in _HEAD else view.current.version, name, value)
            if settled is not None and settled != _contents(view.current):
                await repository.replace_quotation_lines(db, view.current.version.id, settled)
            view = await _summed(db, quotation_id)
            if differences := changed(before, _in_words(view)):
                repository.touch(quotation)
                await record(
                    db, "update", "quotation", quotation_id, _label(quotation), differences
                )
            return view
    except IntegrityError as error:
        raise _refusal(error) from None


def _refusal(error: IntegrityError) -> Exception:
    match broken_constraint(error):
        case "uq_quotation_tenant_id_code":
            return AppError(409, "number_taken", "error.number_taken", ["code"])
        case "fk_quotation_tenant_id_manager_id":  # removed in this moment
            return wrong("manager_id")
        case "fk_quotation_line_tenant_id_unit_id":
            return wrong("lines", "unknown_unit")
        case _:
            return error


# ---- versions and their states


async def _moved(
    db: AsyncSession, quotation: Quotation, before: Mapping[str, Any]
) -> QuotationView:
    """After a change of the state; `before`: the words of then."""
    view = await _summed(db, quotation.id)
    repository.touch(quotation)
    differences = changed(before, _in_words(view))
    await record(db, "update", "quotation", quotation.id, _label(quotation), differences)
    return view


async def send(database: Database, quotation_id: uuid.UUID, version: int) -> QuotationView:
    """From now on it stays as it is, with the costs and the BOMs of this moment."""
    async with database.begin() as db:
        view = await _open(db, quotation_id, version, "draft")
        draft, lines = view.current.version, view.current.lines
        if not lines or any(one.price is None for line in lines for one in line.prices):
            raise AppError(409, "prices_missing", "error.prices_missing", ["lines"])
        if draft.valid_until is not None and draft.valid_until < local_today():
            raise wrong("valid_until", "in_past")
        before = _in_words(view)
        rates = await settings.rates(db)
        costs = await costing.unit_costs(
            db,
            {
                (line.item.id, price.quantity)
                for line in lines
                if line.item
                for price in line.prices
            },
            rates,
        )
        for line in lines:
            for price in line.prices:
                cost = costs.get((line.item.id, price.quantity)) if line.item else None
                if cost is not None:
                    price.unit_cost, price.cost_complete = cost.per_piece, cost.complete
                    price.without_routing = cost.without_routing
                    line.line.bom_id, line.line.bom_revision = cost.bom_id, cost.bom_revision
        draft.exchange_rate = rates.get(draft.currency)
        draft.document = await _kept(db, view)
        draft.status, draft.sent_at = "sent", func.now()
        for one in view.versions[1:]:
            if one.status == "sent":
                one.status = "replaced"
        if view.inquiry:
            await inquiries.follow(db, view.inquiry.id, ("new", "evaluating"), "quoted")
        return await _moved(db, view.quotation, before)


async def _kept(db: AsyncSession, view: QuotationView) -> dict[str, Any]:
    """What the PDF says besides the version itself, all of which may change later."""
    quotation, customer = view.quotation, view.customer
    addresses = await repository.parts_of(db, CustomerAddress, customer.id)
    billing = [one for one in addresses if one.kind == "billing"]
    chosen = next((one for one in billing if one.is_default), None)
    return {
        "code": quotation.code,
        "title": quotation.title,
        "manager": view.manager_name,
        "units": [line.unit_name for line in view.current.lines],
        "seller": await settings.letterhead(db),
        "buyer": {
            "name": customer.name,
            "other_name": customer.other_name,
            "tax_id": customer.tax_id,
            "branch_code": customer.branch_code,
            "address": address_text(chosen) if chosen else None,
        },
    }


def address_text(address: CustomerAddress) -> str:
    """In up to five lines."""
    places = (address.district, " ".join(filter(None, [address.province, address.postcode])))
    country = address.country if address.country != "TH" else None
    lines = (address.recipient, address.line1, address.line2, ", ".join(filter(None, places)))
    return "\n".join(filter(None, [*lines, country]))


async def document(database: Database, quotation_id: uuid.UUID, number: int) -> tuple[str, bytes]:
    """(name of the file, PDF) of a version (FR-DOC-01). As it was sent: neither what the customer
    has chosen since, nor any costs."""
    async with database.begin() as db:
        view = await _view(db, quotation_id)
        found = next((one for one in view.versions if one.number == number), None)
        if found is None:
            raise not_found()
        same = found.number == view.current.version.number
        shown = view.current if same else await _version(db, found)
        kept = found.document or await _kept(db, replace(view, current=shown))
        logo_id = kept["seller"]["logo_id"]
        logo = await settings.logo(db, uuid.UUID(logo_id)) if logo_id else None
    made_at = found.sent_at or utcnow()
    lines = [
        paper.Line(
            line.line.description,
            unit_name,
            line.line.discount,
            [paper.Offer(p.quantity, p.price, shown.amount(line, p)) for p in line.prices],
        )
        for line, unit_name in zip(shown.lines, kept["units"], strict=True)
    ]
    content = paper.Content(
        number=number,
        is_draft=found.status == "draft",
        language=found.language,
        currency=found.currency,
        tax_rate=found.tax_rate,
        discount=found.discount,
        dated=made_at.astimezone(ZONE).date(),
        valid_until=found.valid_until,
        payment_days=found.payment_days,
        payment_from=found.payment_from,
        contact_name=found.contact_name,
        delivery=found.delivery,
        notes=found.notes,
        lines=lines,
        sums=shown.sums_of(lambda line: line.prices),
    )
    made = await pdf.pdf(
        paper.body(content, kept, pdf.data_address(*logo) if logo else None),
        style=paper.STYLE,
        language=found.language,
        title=f"{kept['code']} {kept['title']}",
        made_at=made_at.astimezone(UTC),
        identifier=found.id.hex,
    )
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", kept["code"]).strip("-.") or "quotation"
    return f"{name}-v{number}.pdf", made


async def accept(
    database: Database, quotation_id: uuid.UUID, version: int, chosen: Collection[uuid.UUID]
) -> QuotationView:
    """`chosen`: prices, one of each line that has several."""
    async with database.begin() as db:
        view = await _open(db, quotation_id, version, "sent")
        before = _in_words(view)
        known: set[uuid.UUID] = set()
        for line in view.current.lines:
            wanted = [one for one in line.prices if one.id in chosen]
            if len(line.prices) == 1:
                wanted = line.prices
            if len(wanted) != 1:
                raise wrong("chosen", "choose_quantity")
            wanted[0].chosen = True
            known |= {one.id for one in line.prices}
        if not known.issuperset(chosen):
            raise wrong("chosen")
        view.current.version.status = "accepted"
        if view.inquiry:
            others = ("new", "evaluating", "quoted", "lost")
            await inquiries.follow(db, view.inquiry.id, others, "won")
        return await _moved(db, view.quotation, before)


async def reject(
    database: Database, quotation_id: uuid.UUID, version: int, reason: str
) -> QuotationView:
    async with database.begin() as db:
        view = await _open(db, quotation_id, version, "sent")
        before = _in_words(view)
        view.current.version.status = "rejected"
        view.current.version.reject_reason = reason
        return await _moved(db, view.quotation, before)


async def reopen(database: Database, quotation_id: uuid.UUID, version: int) -> QuotationView:
    """The customer has changed their mind, or it was a mistake."""
    async with database.begin() as db:
        view = await _open(db, quotation_id, version, "accepted", "rejected")
        made = (*order_repository.ALIVE, CustomerOrder.quotation_id == quotation_id)
        if orders := await order_repository.orders_where(db, *made):
            raise in_use([f"{order.code} {customer.name}" for order, customer in orders])
        before = _in_words(view)
        if (
            view.current.version.status == "accepted"
            and view.inquiry
            and not await repository.is_accepted(db, view.inquiry.id, but=quotation_id)
        ):
            await inquiries.follow(db, view.inquiry.id, ("won",), "quoted")
        view.current.version.status = "sent"
        view.current.version.reject_reason = None
        for line in view.current.lines:
            for price in line.prices:
                price.chosen = False
        return await _moved(db, view.quotation, before)


async def new_version(database: Database, quotation_id: uuid.UUID, version: int) -> QuotationView:
    """A draft that begins with what was sent."""
    async with database.begin() as db:
        # before the quotation, as everywhere
        await hold_items(
            db, [one.line.item_id for one in (await _view(db, quotation_id)).current.lines]
        )
        view = await _open(db, quotation_id, version, "sent", "rejected")
        before = _in_words(view)
        old, number = view.current.version, view.quotation.number + 1
        days = (await settings.company_settings(db)).quotation_days
        terms = {name: getattr(old, name) for name in _TERMS}
        terms["valid_until"] = local_today() + timedelta(days=days)
        draft = QuotationVersion(quotation_id=quotation_id, number=number, status="draft", **terms)
        db.add(draft)
        await db.flush()
        await repository.replace_quotation_lines(db, draft.id, _contents(view.current))
        view.quotation.number = number
        return await _moved(db, view.quotation, before)


async def discard_draft(database: Database, quotation_id: uuid.UUID, version: int) -> QuotationView:
    """Back to the version before, which was sent."""
    async with database.begin() as db:
        view = await _open(db, quotation_id, version, "draft")
        if len(view.versions) == 1:  # then the quotation itself is to be deleted
            raise wrong_status()
        before = _in_words(view)
        view.quotation.number = view.versions[1].number
        await db.delete(view.current.version)
        return await _moved(db, view.quotation, before)


async def delete(database: Database, quotation_id: uuid.UUID, version: int) -> None:
    async with database.begin() as db:
        view = await _open(db, quotation_id, version)
        if view.current.version.status == "accepted":
            raise wrong_status()
        view.quotation.deleted_at = func.now()
        await record(db, "delete", "quotation", quotation_id, _label(view.quotation))


async def restore(database: Database, quotation_id: uuid.UUID, version: int) -> QuotationView:
    async with database.begin() as db:
        view = await _view(db, quotation_id)
        customer = await inquiries.hold_customer(db, view.customer.id)
        used = await repository.items_of_quotation(db, quotation_id)
        held = await items.hold_items(db, used) if used else {}
        inquiry = await inquiries.hold(db, view.inquiry.id) if view.inquiry else None
        view = await _view(db, quotation_id, lock=True)
        await check_version(db, "quotation", view.quotation, version)
        if view.quotation.deleted_at is None:
            return view
        gone = [f"{o.code} {o.name}" for o in [customer, *held.values()] if o.deleted_at]
        if inquiry is not None and inquiry.deleted_at is not None:
            gone.append(f"{inquiry.code} {inquiry.title}")
        if gone:
            raise uses_deleted(gone)
        view.quotation.deleted_at = None
        await record(db, "restore", "quotation", quotation_id, _label(view.quotation))
        return view


# ---- for customer orders, in their transaction


async def view(db: AsyncSession, quotation_id: uuid.UUID, *, lock: bool = False) -> QuotationView:
    return await _view(db, quotation_id, lock=lock)


# ---- sums and costs of what is being typed


@dataclass(frozen=True)
class CalculatedPrice:
    amount: Decimal | None
    cost: costing.UnitCost | None = None
    margin: Decimal | None = None
    suggested: Decimal | None = None


@dataclass(frozen=True)
class Calculation:
    lines: list[list[CalculatedPrice]]
    sums: sales.Sums | None
    rate_known: bool


async def calculate(
    database: Database,
    *,
    currency: str,
    discount: Decimal,
    tax_rate: Decimal,
    lines: Sequence[Mapping[str, Any]],
    markup: Decimal | None,
    with_costs: bool,
) -> Calculation:
    decimals = sales.decimals_of(currency)
    costs: Mapping[tuple[uuid.UUID, Decimal], costing.UnitCost] = {}
    rate: Decimal | None = None
    if with_costs:
        async with database.begin() as db:
            wanted = {
                (line["item_id"], one["quantity"])
                for line in lines
                if line["item_id"]
                for one in line["prices"]
            }
            rates = await settings.rates(db)
            costs = await costing.unit_costs(db, wanted, rates)
            rate = rates.get(currency)

    def one_price(line: Mapping[str, Any], one: Mapping[str, Any]) -> CalculatedPrice:
        price, off = one["price"], line["discount"]
        amount = None
        if price is not None:
            amount = sales.line_sum(one["quantity"], price, off, decimals)
        cost = costs.get((line["item_id"], one["quantity"]))
        if cost is None or cost.per_piece is None or not cost.complete or not rate:
            return CalculatedPrice(amount, cost)
        margin = suggested = None
        if price is not None:
            margin = sales.margin(price, off, discount, rate, cost.per_piece)
        if markup is not None:
            suggested = sales.suggested_price(cost.per_piece, markup, rate, decimals)
        return CalculatedPrice(amount, cost, margin, suggested)

    found = [[one_price(line, one) for one in line["prices"]] for line in lines]
    amounts = [prices[0].amount for prices in found if len(prices) == 1]
    known = [amount for amount in amounts if amount is not None]
    sums = None
    if found and len(known) == len(found):
        sums = sales.document(known, discount, tax_rate, decimals)
    return Calculation(found, sums, rate is not None)
