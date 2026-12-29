"""Vendors and purchase terms of a company (FR-VEN, FR-ITM-07).

As in the items module, the database finds what is taken or in use, also when two people save at
the same moment; `_refusal` says it in words.
"""

import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm.attributes import flag_modified

from app.core.access import Access, not_found
from app.core.action_log import Changes, changed, record
from app.core.db import broken_constraint
from app.core.errors import AppError, in_use, wrong
from app.core.fields import plain
from app.core.lists import ListQuery
from app.core.numbers import take_number
from app.core.once import Submission, earlier_result, remember
from app.core.versions import check_version
from app.domain.purchasing import price_per_unit, rank, thai_tax_id_fits
from app.modules.items import service as items
from app.modules.items.service import Item
from app.modules.purchasing import repository
from app.modules.purchasing.models import PurchaseTerm, Vendor, VendorContact
from app.modules.settings import service as settings

type Database = async_sessionmaker[AsyncSession]

MOST_TERMS = 50  # of one item

_VENDOR_FIELDS = (
    "code",
    "name",
    "other_name",
    "tax_id",
    "branch_code",
    "phone",
    "email",
    "website",
    "address_line1",
    "address_line2",
    "district",
    "province",
    "postcode",
    "country",
    "currency",
    "lead_time_days",
    "payment_days",
    "payment_from",
    "notes",
)
_CONTACT_FIELDS = ("name", "job_title", "phone", "email")
_TERM_FIELDS = (
    "priority",
    "vendor_part_no",
    "price",
    "lead_time_days",
    "min_quantity",
    "vendor_unit",
    "conversion",
    "whole_units_only",
)


@dataclass(frozen=True)
class VendorView:
    vendor: Vendor
    contacts: Sequence[VendorContact]


@dataclass(frozen=True)
class TermView:
    term: PurchaseTerm
    item: Item
    unit_name: str
    vendor: Vendor
    is_best: bool

    @property
    def price_per_unit(self) -> Decimal:
        return price_per_unit(self.term.price, self.term.conversion)


def may_see_costs(actor: Access) -> bool:
    return "costs:read" in actor.permissions


def _label(named: Vendor | Item) -> str:
    return f"{named.code} {named.name}"


# ---- vendors


def _people(contacts: Iterable[VendorContact]) -> list[dict[str, Any]]:
    return [{name: getattr(c, name) for name in _CONTACT_FIELDS} for c in contacts]


def _in_words(view: VendorView) -> dict[str, Any]:
    """A vendor as the action log shows it."""
    people = [", ".join(filter(None, person.values())) for person in _people(view.contacts)]
    state = {name: getattr(view.vendor, name) for name in _VENDOR_FIELDS}
    return state | {"contacts": "; ".join(people) or None}


def _settled_vendor(vendor: Mapping[str, Any], sent: Mapping[str, Any]) -> dict[str, Any]:
    """Checked, and without what has no meaning in the country of the vendor (FR-VEN-02)."""
    settled = dict(vendor)
    if vendor["country"] != "TH":
        if sent.get("branch_code"):
            raise wrong("branch_code", "not_applicable")
        settled["branch_code"] = None
        return settled
    if vendor["tax_id"]:
        settled["tax_id"] = vendor["tax_id"].replace("-", "").replace(" ", "")
        if not thai_tax_id_fits(settled["tax_id"]):
            raise wrong("tax_id", "tax_id_check_digit")
    branch = vendor["branch_code"]
    if branch and not (len(branch) == 5 and branch.isascii() and branch.isdigit()):
        raise wrong("branch_code")
    return settled


async def list_vendors(
    database: Database, query: ListQuery, *, deleted: bool
) -> tuple[list[Vendor], int, bool]:
    condition = Vendor.deleted_at.is_not(None) if deleted else Vendor.deleted_at.is_(None)
    async with database.begin() as db:
        return await repository.list_vendors(db, [condition], query)


async def get_vendor(database: Database, vendor_id: uuid.UUID) -> VendorView:
    """Also a deleted one: its page says so (AC-COM-40)."""
    async with database.begin() as db:
        return await _vendor(db, vendor_id)


async def _vendor(db: AsyncSession, vendor_id: uuid.UUID, *, lock: bool = False) -> VendorView:
    vendor = await repository.vendor_by_id(db, vendor_id, lock=lock)
    if vendor is None:
        raise not_found()
    return VendorView(vendor, await repository.contacts_of(db, vendor_id))


async def create_vendor(database: Database, sent: Submission, values: dict[str, Any]) -> VendorView:
    contacts = values.pop("contacts")
    settled = _settled_vendor(values, values)
    settled["code"] = settled["code"] or await take_number(
        database, "vendor", repository.vendor_has_code
    )
    vendor = Vendor(**settled)
    try:
        async with database.begin() as db:
            if (earlier := await earlier_result(db, sent)) is not None:
                return await _vendor(db, earlier)
            db.add(vendor)
            await db.flush()
            await remember(db, sent, vendor.id)
            await repository.replace_contacts(db, vendor.id, contacts)
            view = await _vendor(db, vendor.id)
            content = {k: (None, v) for k, v in _in_words(view).items() if v is not None}
            await record(db, "create", "vendor", vendor.id, _label(vendor), content)
            return view
    except IntegrityError as error:
        raise _refusal(error) from None


async def _changeable(db: AsyncSession, vendor_id: uuid.UUID, version: int) -> VendorView:
    view = await _vendor(db, vendor_id, lock=True)
    if view.vendor.deleted_at is not None:
        raise AppError(409, "record_deleted", "error.record_deleted")
    await check_version(db, "vendor", view.vendor, version)
    return view


async def update_vendor(
    database: Database, vendor_id: uuid.UUID, version: int, values: dict[str, Any]
) -> VendorView:
    """`values` has only what changes; `contacts` are all of them."""
    contacts = values.pop("contacts", None)
    try:
        async with database.begin() as db:
            view = await _changeable(db, vendor_id, version)
            vendor, before = view.vendor, _in_words(view)
            present = {name: getattr(vendor, name) for name in _VENDOR_FIELDS}
            for name, value in _settled_vendor(present | values, values).items():
                setattr(vendor, name, value)
            if contacts is not None and contacts != _people(view.contacts):
                await repository.replace_contacts(db, vendor_id, contacts)
                flag_modified(vendor, "name")  # raises the version: they belong to the vendor
            await db.flush()
            view = await _vendor(db, vendor_id)
            if differences := changed(before, _in_words(view)):
                await record(db, "update", "vendor", vendor_id, _label(vendor), differences)
            return view
    except IntegrityError as error:
        raise _refusal(error) from None


async def delete_vendor(database: Database, vendor_id: uuid.UUID, version: int) -> None:
    async with database.begin() as db:
        vendor = (await _changeable(db, vendor_id, version)).vendor
        if users := await repository.items_of_vendor(db, vendor_id, limit=11):
            present = [item for item in users if item.deleted_at is None]
            raise in_use([_label(i) for i in present or users], only_deleted=not present)
        vendor.deleted_at = func.now()
        await record(db, "delete", "vendor", vendor_id, _label(vendor))


async def restore_vendor(database: Database, vendor_id: uuid.UUID, version: int) -> VendorView:
    async with database.begin() as db:
        view = await _vendor(db, vendor_id, lock=True)
        await check_version(db, "vendor", view.vendor, version)
        if view.vendor.deleted_at is not None:
            view.vendor.deleted_at = None
            await record(db, "restore", "vendor", vendor_id, _label(view.vendor))
        return view


def _refusal(error: IntegrityError) -> Exception:
    match broken_constraint(error):
        case "uq_vendor_tenant_id_code":
            return AppError(409, "number_taken", "error.number_taken", ["code"])
        case "fk_purchase_term_tenant_id_vendor_id_currency":
            return AppError(409, "currency_in_use", "error.currency_in_use", ["currency"])
        case _:
            return error


# ---- purchase terms


type Rates = Mapping[str, Decimal]


def _in_order(terms: Iterable[PurchaseTerm], rates: Rates) -> list[PurchaseTerm]:
    return sorted(
        terms,
        key=lambda t: rank(t.priority, t.price, t.conversion, rates.get(t.currency), t.id),
    )


def _best(item: Item, terms: Sequence[PurchaseTerm], rates: Rates) -> uuid.UUID | None:
    """Of an item that is made nobody buys, even if it was bought before (FR-VEN-08)."""
    return _in_order(terms, rates)[0].id if terms and item.source == "purchased" else None


async def _terms_of(db: AsyncSession, item: Item) -> list[TermView]:
    rows = {row[0].id: row for row in await repository.terms_of_item(db, item.id)}
    rates = await settings.rates(db)
    ordered = _in_order((row[0] for row in rows.values()), rates)
    best = _best(item, ordered, rates)
    return [TermView(*rows[term.id], is_best=term.id == best) for term in ordered]


async def terms_of_item(database: Database, actor: Access, item_id: uuid.UUID) -> list[TermView]:
    """All of them, the best first; without costs by vendor, as the order would tell the prices."""
    async with database.begin() as db:
        item = await items.find_item(db, item_id)
        if item is None:
            raise not_found()
        views = await _terms_of(db, item)
    if not may_see_costs(actor):
        views.sort(key=lambda v: (-v.term.priority, v.vendor.name.lower(), v.term.id))
    return views


@dataclass(frozen=True)
class Offer:
    """A purchase term as an estimate needs it."""

    vendor_id: uuid.UUID
    vendor_name: str
    currency: str
    price: Decimal
    min_quantity: Decimal
    vendor_unit: str | None
    conversion: Decimal
    lead_time_days: int | None


async def terms_in_order(
    db: AsyncSession, item_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, list[Offer]]:
    """By item, the best first (BR-PUR-001)."""
    rates = await settings.rates(db)
    rows = {row[0].id: row for row in await repository.terms_of_items(db, item_ids)}
    found: dict[uuid.UUID, list[Offer]] = {}
    for term in _in_order((row[0] for row in rows.values()), rates):
        vendor = rows[term.id][3]
        days = term.lead_time_days if term.lead_time_days is not None else vendor.lead_time_days
        found.setdefault(term.item_id, []).append(
            Offer(
                vendor.id,
                vendor.name,
                term.currency,
                term.price,
                term.min_quantity,
                term.vendor_unit,
                term.conversion,
                days,
            )
        )
    return found


async def users_of_item(db: AsyncSession, item_id: uuid.UUID) -> list[str]:
    """The vendors whose terms keep an item from being deleted (FR-ITM-06)."""
    rows = await repository.terms_of_item(db, item_id)
    return sorted({row[3].name for row in rows})


async def terms_of_vendor(
    database: Database, vendor_id: uuid.UUID, query: ListQuery
) -> tuple[list[TermView], int, bool]:
    async with database.begin() as db:
        await _vendor(db, vendor_id)
        rows, total, more = await repository.list_terms_of_vendor(db, vendor_id, query)
        others = await repository.terms_by_item(db, {row[1].id for row in rows})
        rates = await settings.rates(db)
        views = [
            TermView(*row, is_best=row[0].id == _best(row[1], others[row[1].id], rates))
            for row in rows
        ]
    return views, total, more


async def _term(db: AsyncSession, term_id: uuid.UUID) -> TermView:
    row = await repository.term_by_id(db, term_id)
    if row is None:
        raise not_found()
    [view] = [view for view in await _terms_of(db, row[1]) if view.term.id == term_id]
    return view


def _term_state(term: PurchaseTerm) -> dict[str, Any]:
    state = {name: getattr(term, name) for name in _TERM_FIELDS}
    return {k: plain(v) if isinstance(v, Decimal) else v for k, v in state.items()}


def _without_costs(changes: Changes) -> Changes:
    """The log tells that a price has changed, but not from what to what (BR-GEN-016)."""
    return {name: None if name == "price" else both for name, both in changes.items()}


def _term_label(item: Item, vendor: Vendor) -> str:
    return f"{_label(item)} – {vendor.name}"


def _check_costs(actor: Access, sent: Mapping[str, Any]) -> None:
    if "price" in sent and "costs:update" not in actor.permissions:
        raise AppError(403, "forbidden", "error.forbidden")


def _settled_term(term: Mapping[str, Any], sent: Mapping[str, Any]) -> dict[str, Any]:
    """Without a unit of the vendor there is nothing to convert (FR-VEN-07)."""
    settled = {**term, "min_quantity": term["min_quantity"] or Decimal(0)}
    if term["vendor_unit"]:
        if term["conversion"] is None:
            raise wrong("conversion")
        return settled
    if (sent.get("conversion") or 1) != 1:
        raise wrong("conversion", "not_applicable")
    if sent.get("whole_units_only"):
        raise wrong("whole_units_only", "not_applicable")
    return {**settled, "conversion": Decimal(1), "whole_units_only": False}


async def _buyable(db: AsyncSession, item_id: uuid.UUID) -> Item:
    item = await items.find_item(db, item_id, lock=True)
    if item is None or item.deleted_at is not None:
        raise wrong("item_id")
    if item.source != "purchased":
        raise wrong("item_id", "not_applicable")
    return item


async def create_term(
    database: Database, actor: Access, sent: Submission, values: dict[str, Any]
) -> TermView:
    _check_costs(actor, values)
    settled = _settled_term(values, values)
    async with database.begin() as db:
        if (earlier := await earlier_result(db, sent)) is not None:
            return await _term(db, earlier)
        item = await _buyable(db, values["item_id"])  # locked: also for the number of its terms
        vendor = await repository.vendor_by_id(db, values["vendor_id"], lock=True)
        if vendor is None or vendor.deleted_at is not None:
            raise wrong("vendor_id")
        if len(await repository.terms_of_item(db, item.id)) >= MOST_TERMS:
            raise AppError(409, "too_many", "error.too_many", details={"most": MOST_TERMS})
        term = PurchaseTerm(**settled, unit_id=item.unit_id, currency=vendor.currency)
        db.add(term)
        await db.flush()
        await remember(db, sent, term.id)
        content: Changes = {
            k: (None, v) for k, v in _term_state(term).items() if v is not None and v is not False
        }
        label = _term_label(item, vendor)
        await record(db, "create", "purchase_term", term.id, label, _without_costs(content))
        return await _term(db, term.id)


async def _own_term(db: AsyncSession, term_id: uuid.UUID, version: int) -> repository.TermRow:
    row = await repository.term_by_id(db, term_id, lock=True)
    if row is None:
        raise not_found()
    await check_version(db, "purchase_term", row[0], version)
    return row


async def update_term(
    database: Database, actor: Access, term_id: uuid.UUID, version: int, values: dict[str, Any]
) -> TermView:
    """`values` has only what changes."""
    _check_costs(actor, values)
    async with database.begin() as db:
        term, item, _, vendor = await _own_term(db, term_id, version)
        before = _term_state(term)
        present = {name: getattr(term, name) for name in _TERM_FIELDS}
        if values.get("vendor_unit") and not term.vendor_unit and not values.get("conversion"):
            raise wrong("conversion")  # the 1 of a term without a unit is nobody's answer
        settled = _settled_term(present | values, values)
        # What the price is for is a part of the price (FR-VEN-09).
        if any(settled[name] != present[name] for name in ("vendor_unit", "conversion")):
            _check_costs(actor, {"price": None})
        for name, value in settled.items():
            setattr(term, name, value)
        await db.flush()
        if differences := changed(before, _term_state(term)):
            hidden = _without_costs(differences)
            label = _term_label(item, vendor)
            await record(db, "update", "purchase_term", term_id, label, hidden)
        return await _term(db, term_id)


async def delete_term(database: Database, term_id: uuid.UUID, version: int) -> None:
    async with database.begin() as db:
        term, item, _, vendor = await _own_term(db, term_id, version)
        await db.delete(term)
        await record(db, "delete", "purchase_term", term_id, _term_label(item, vendor))
