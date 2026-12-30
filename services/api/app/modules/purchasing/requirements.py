"""What has to be bought: what orders wait for, and what goes below its reorder point (FR-PUR-08,
09, FR-INV-13). Nothing here is stored; ordering makes purchase orders that nobody has sent yet.
"""

import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.clock import local_today
from app.core.errors import AppError, uses_deleted, wrong
from app.core.numbers import take_number
from app.core.once import Submission, earlier_result, remember
from app.domain import exact, search
from app.modules.inventory import service as inventory
from app.modules.items import service as items
from app.modules.items.service import Item
from app.modules.purchasing import order_repository as own
from app.modules.purchasing import orders, repository
from app.modules.purchasing import service as vendors
from app.modules.purchasing.models import PurchaseOrder, PurchaseTerm
from app.modules.settings import service as settings

type Database = async_sessionmaker[AsyncSession]
type Offers = Sequence[vendors.Offer]

MOST_ROWS = 1000  # that are shown; the most urgent ones
_NOTHING = Decimal(0)


def _is_made(item: Item) -> bool:
    return item.source == "made"


@dataclass(frozen=True)
class Row:
    """`id`: of the gap, or of the item for the reorder list."""

    id: uuid.UUID
    item: Item
    unit_name: str
    offers: Offers  # of each vendor its best for `suggested`, the best vendor first
    in_orders: Decimal  # of what is needed here: in purchase orders that were not sent yet
    seen: Decimal  # of the item in all of those, which must be the same when it is ordered
    suggested: Decimal

    @property
    def is_made(self) -> bool:
        return _is_made(self.item)


@dataclass(frozen=True)
class Requirement(Row):
    missing: Decimal
    order_kind: str
    order_id: uuid.UUID
    order_code: str
    needed_on: date

    @property
    def order_by(self) -> date:
        """The last day on which it comes in time (BR-PUR-007)."""
        days = (self.offers[0].lead_time_days or 0) if self.offers else 0
        return self.needed_on - timedelta(days=days)


@dataclass(frozen=True)
class Reorder(Row):
    projected: Decimal
    reorder_point: Decimal
    missing: Decimal  # for orders, which are in the other list


@dataclass(frozen=True)
class Lists:
    requirements: list[Requirement]
    reorders: list[Reorder]
    more: bool


@dataclass(frozen=True)
class Wanted:
    id: uuid.UUID
    is_reorder: bool
    quantity: Decimal  # in stock units
    vendor_id: uuid.UUID
    # As the page has shown them.
    seen: Decimal
    suggested: Decimal


def _offers_for(offers: Offers, quantity: Decimal) -> Offers:
    """One of each vendor (BR-PUR-002); the vendor with the best one first."""
    fits = [one for one in offers if exact.multiply(one.min_quantity, one.conversion) <= quantity]
    chosen: dict[uuid.UUID, vendors.Offer] = {}
    for one in [*fits, *offers]:
        chosen.setdefault(one.vendor_id, one)
    return list(chosen.values())


async def _lists(db: AsyncSession, item_ids: Collection[uuid.UUID] | None = None) -> Lists:
    """All of them, or those of some items."""
    today = local_today()
    gaps = await inventory.bookings.gaps(db, item_ids)
    low = await inventory.below_reorder_point(db, item_ids)
    names = await inventory.bookings.names_of(db, {gap.order_id for gap, _, _ in gaps})
    found = {item.id for _, item, _ in gaps} | {one.item.id for one in low}
    seen = await own.in_new_orders(db, found)
    # Of an item that is made nobody buys, even if it was bought before (FR-VEN-08).
    bought = {i.id for i in [*(i for _, i, _ in gaps), *(o.item for o in low)] if not _is_made(i)}
    terms = await vendors.terms_in_order(db, bought, await settings.rates(db))
    left = dict(seen)  # goes to the gaps, the most urgent first, as it will when it is ordered

    def take(item_id: uuid.UUID, most: Decimal) -> Decimal:
        part = min(left.get(item_id, _NOTHING), max(most, _NOTHING))
        left[item_id] = left.get(item_id, _NOTHING) - part
        return part

    requirements: list[Requirement] = []
    missing: dict[uuid.UUID, Decimal] = {}
    for gap, item, unit_name in gaps:
        missing[item.id] = missing.get(item.id, _NOTHING) + gap.quantity
        in_orders = take(item.id, gap.quantity)
        suggested = gap.quantity - in_orders
        requirements.append(
            Requirement(
                id=gap.id,
                item=item,
                unit_name=unit_name,
                offers=_offers_for(terms.get(item.id, ()), suggested),
                in_orders=in_orders,
                seen=seen.get(item.id, _NOTHING),
                suggested=suggested,
                missing=gap.quantity,
                order_kind=gap.order_kind,
                order_id=gap.order_id,
                order_code=names.get(gap.order_id, ""),
                needed_on=gap.needed_on or today,
            )
        )
    reorders: list[Reorder] = []
    for one in low:
        waiting = missing.get(one.item.id, _NOTHING)
        # What orders wait for is in the other list: here only what is needed besides.
        more = max(one.reorder_point - one.projected - waiting, _NOTHING)
        in_orders = take(one.item.id, more)
        reorders.append(
            Reorder(
                id=one.item.id,
                item=one.item,
                unit_name=one.unit_name,
                offers=_offers_for(terms.get(one.item.id, ()), more - in_orders),
                in_orders=in_orders,
                seen=seen.get(one.item.id, _NOTHING),
                suggested=more - in_orders,
                projected=one.projected,
                reorder_point=one.reorder_point,
                missing=waiting,
            )
        )
    requirements.sort(key=lambda row: (row.order_by, row.item.code, row.order_code))
    return Lists(requirements, reorders, more=False)


async def lists(database: Database, q: str | None) -> Lists:
    async with database.begin() as db:
        found = await _lists(db)

    def fits(row: Row, *more: str) -> bool:
        names = (one.vendor_name for one in row.offers)
        text = " ".join([row.item.code, row.item.name, *names, *more])
        return search.matches(q or "", text)

    requirements = [one for one in found.requirements if fits(one, one.order_code)]
    reorders = [one for one in found.reorders if fits(one)]
    return Lists(
        requirements[:MOST_ROWS],
        reorders[:MOST_ROWS],
        more=max(len(requirements), len(reorders)) > MOST_ROWS,
    )


# ---- ordering


def _changed() -> AppError:
    return AppError(409, "requirements_changed", "error.requirements_changed")


def _checked(found: Lists, wanted: Sequence[Wanted]) -> list[tuple[Row, Wanted]]:
    """Each with its row as it is now, if nobody has ordered it meanwhile (AC-PUR-32)."""
    gaps: Mapping[uuid.UUID, Row] = {one.id: one for one in found.requirements}
    low: Mapping[uuid.UUID, Row] = {one.id: one for one in found.reorders}
    result: list[tuple[Row, Wanted]] = []
    changed: set[str] = set()
    for one in wanted:
        row = (low if one.is_reorder else gaps).get(one.id)
        if row is None:  # its goods have come, or nobody waits any more
            raise _changed()
        if row.seen != one.seen:
            changed.add(f"{row.item.code} {row.item.name}")
        elif row.suggested != one.suggested:  # ordered and sent already, or something has come
            raise _changed()
        if row.is_made:
            raise wrong("lines", "item_is_made")
        result.append((row, one))
    if changed:
        details = {"names": ", ".join(sorted(changed))}
        raise AppError(409, "ordered_meanwhile", "error.ordered_meanwhile", details=details)
    return result


async def _items_of(db: AsyncSession, wanted: Sequence[Wanted]) -> set[uuid.UUID]:
    gaps = {one.id for one in wanted if not one.is_reorder}
    low = {one.id for one in wanted if one.is_reorder}
    return low | await inventory.bookings.items_of_gaps(db, gaps)


def _of_vendor(sent: Submission, vendor_id: uuid.UUID) -> Submission:
    """One press makes several orders, and each is remembered."""
    return replace(sent, key=uuid.uuid5(sent.key, str(vendor_id)))


async def order(
    database: Database,
    sent: Submission,
    wanted: Sequence[Wanted],
    manager_id: uuid.UUID | None,
) -> list[PurchaseOrder]:
    """One new purchase order for each vendor, with one line for each item (FR-PUR-09)."""
    if len({(one.id, one.is_reorder) for one in wanted}) < len(wanted):
        raise wrong("lines")
    vendor_ids = sorted({one.vendor_id for one in wanted})
    codes = [await take_number(database, "purchase_order", own.order_has_code) for _ in vendor_ids]
    made: list[PurchaseOrder] = []
    try:
        async with database.begin() as db:
            earlier = [await earlier_result(db, _of_vendor(sent, one)) for one in vendor_ids]
            if done := [one for one in earlier if one is not None]:
                return await own.orders_by_id(db, done)
            held = {one: await orders.hold_vendor(db, one) for one in vendor_ids}
            item_ids = await _items_of(db, wanted)
            # Whoever orders the same items waits here, and then sees these orders.
            await inventory.lock_items(db, item_ids)
            stocked = await items.hold_items(db, item_ids) if item_ids else {}
            if gone := [f"{i.code} {i.name}" for i in stocked.values() if i.deleted_at]:
                raise uses_deleted(gone)
            rows = _checked(await _lists(db, item_ids), wanted)
            terms: dict[tuple[uuid.UUID, uuid.UUID], list[PurchaseTerm]] = {}
            for term, _, _, vendor in await repository.terms_of_items(db, item_ids):
                terms.setdefault((vendor.id, term.item_id), []).append(term)
            for vendor_id, code in zip(vendor_ids, codes, strict=True):
                needed: dict[uuid.UUID, tuple[Item, Decimal]] = {}
                for row, one in rows:
                    if one.vendor_id == vendor_id:
                        before = needed.get(row.item.id, (row.item, _NOTHING))[1]
                        needed[row.item.id] = (row.item, before + one.quantity)
                vendor = held[vendor_id]
                lines: list[orders.Line] = []
                for item, quantity in needed.values():
                    asked = orders.proposal_of(
                        vendor,
                        terms.get((vendor_id, item.id), []),
                        quantity,
                    )
                    lines.append(
                        {
                            "id": None,
                            "item_id": item.id,
                            "unit_id": item.unit_id,
                            "description": item.name,
                            "vendor_part_no": asked.vendor_part_no,
                            "quantity": asked.quantity or quantity,
                            "vendor_unit": asked.vendor_unit,
                            "conversion": asked.conversion,
                            "price": asked.price,
                            "expected_on": asked.expected_on,
                        }
                    )
                if len(lines) > orders.MOST_LINES:
                    details = {"most": orders.MOST_LINES}
                    raise AppError(409, "too_many", "error.too_many", ["lines"], details)
                view = await orders.begin(db, code, vendor, manager_id, lines)
                await remember(db, _of_vendor(sent, vendor_id), view.order.id)
                made.append(view.order)
    except IntegrityError as error:
        raise orders.refusal(error) from None
    return made
