"""Where goods came from, and how an order went compared with what was thought (FR-FBK-02, 05)."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.access import not_found
from app.core.clock import ZONE
from app.core.errors import AppError
from app.domain import exact, sales
from app.modules.crm import service as crm
from app.modules.crm.service import Customer, CustomerOrder
from app.modules.feedback import repository
from app.modules.inventory import service as inventory
from app.modules.manufacturing import service as manufacturing
from app.modules.purchasing import service as purchasing
from app.modules.shipping import service as shipping

type Database = async_sessionmaker[AsyncSession]


@dataclass(frozen=True)
class Made:
    order_id: uuid.UUID
    code: str
    bom_id: uuid.UUID | None
    bom_code: str | None
    bom_revision: int | None


@dataclass(frozen=True)
class Bought:
    order_id: uuid.UUID
    code: str
    vendor_id: uuid.UUID
    vendor_name: str


@dataclass(frozen=True)
class Source:
    """Empty, if it is about no lot."""

    made: Made | None = None
    bought: Bought | None = None
    others: Sequence[tuple[CustomerOrder, Customer]] = ()  # who also got some of the lot


async def source(database: Database, feedback_id: uuid.UUID) -> Source:
    async with database.begin() as db:
        row = await repository.by_id(db, feedback_id)
        if row is None:
            raise not_found()
        one = row[0]
        goods = await repository.goods(db, one.shipment_line_id) if one.shipment_line_id else None
        if goods is None or goods.line.lot_id is None:
            return Source()
        lots, document = await inventory.origin(db, goods.line.lot_id)
        others = await shipping.orders_with_lots(db, lots, one.order_id)
        made = bought = None
        if document and document[0] == manufacturing.KIND:
            found = await manufacturing.made_with(db, document[1])
            if found:
                order, bom_code = found
                made = Made(order.id, order.code, order.bom_id, bom_code, order.bom_revision)
        elif document:
            with_vendor = await purchasing.bought_with(db, document[1])
            if with_vendor:
                purchase, vendor = with_vendor
                bought = Bought(purchase.id, purchase.code, vendor.id, vendor.name)
        return Source(made, bought, [(order, customer) for order, customer in others])


@dataclass(frozen=True)
class Costs:
    """In the currency of the company (BR-SAL-014)."""

    quoted: Decimal
    actual: Decimal
    complete: bool  # False: something of it is not known
    quoted_margin: Decimal | None
    actual_margin: Decimal | None

    @property
    def more(self) -> Decimal:
        return exact.add(self.actual, -self.quoted)


@dataclass(frozen=True)
class Comparison:
    due_on: date | None  # of the line that was the latest
    shipped_on: date  # that line; without a day for any line: the last one
    delivered_on: date | None  # when the last shipment was received, once all were
    days_late: int | None  # below 0: early
    costs: Costs | None  # only for an order that was made from a quotation


async def comparison(database: Database, order_id: uuid.UUID) -> Comparison:
    async with database.begin() as db:
        view = await crm.to_ship(db, order_id)
        if not view.order.is_shipped:
            raise AppError(409, "not_all_shipped", "error.not_all_shipped")
        sent = await shipping.sent_lines(db, order_id)
        received = [one.delivered_on for one in await shipping.of_order(db, order_id)]
        costs = await _costs(db, view, [line.id for line, _ in sent if line.lot_id])
    last: dict[uuid.UUID, date] = {}
    for line, moment in sent:
        if line.order_line_id is not None:
            day = moment.astimezone(ZONE).date()
            last[line.order_line_id] = max(day, last.get(line.order_line_id, day))
    due = [
        ((last[one.line.id] - one.needed_on).days, one.needed_on, last[one.line.id])
        for one in view.lines
        if one.needed_on is not None and one.line.id in last
    ]
    days_late, due_on, shipped_on = max(due) if due else (None, None, max(last.values()))
    days = [day for day in received if day is not None]
    delivered_on = max(days) if days and len(days) == len(received) else None
    return Comparison(due_on, shipped_on, delivered_on, days_late, costs)


async def _costs(
    db: AsyncSession, view: crm.OrderView, sent_ids: Sequence[uuid.UUID]
) -> Costs | None:
    quoted = await crm.quoted(db, view)
    if quoted is None:
        return None
    thought, complete = Decimal(0), True
    for one in view.lines:
        unit_cost = quoted.unit_costs[one.line.id]
        if unit_cost is None or not one.is_stocked:  # of a service nobody knows what it has cost
            complete = False
        if unit_cost is not None:
            thought = exact.add(thought, exact.multiply(unit_cost, one.line.quantity))
    used = await inventory.uses.of_lines(db, sent_ids)
    actual = sum((one.value for one in used.values()), Decimal(0))
    thought = exact.rounded(thought, 2)
    sums = view.sums
    margins: tuple[Decimal | None, Decimal | None] = (None, None)
    if complete and sums and quoted.rate:
        paid = exact.multiply(sums.net, quoted.rate)
        margins = (sales.share_left(paid, thought), sales.share_left(paid, actual))
    return Costs(thought, actual, complete, *margins)
