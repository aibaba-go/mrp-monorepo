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
    ready_on: date | None  # when all of that line had left
    shipped_on: date  # the last shipment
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
        costs = await _costs(db, view, [line for line, _ in sent])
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
    days_late, due_on, ready_on = max(due) if due else (None, None, None)
    days = [day for day in received if day is not None]
    delivered_on = max(days) if days and len(days) == len(received) else None
    return Comparison(due_on, ready_on, max(last.values()), delivered_on, days_late, costs)


async def _costs(
    db: AsyncSession, view: crm.OrderView, sent: Sequence[shipping.ShipmentLine]
) -> Costs | None:
    """Only of lines of which both are known, so that they can be compared."""
    quoted = await crm.quoted(db, view)
    if quoted is None:
        return None
    used = await inventory.uses.of_lines(db, [line.id for line in sent if line.lot_id])
    spent: dict[uuid.UUID | None, Decimal] = {}
    unknown = {line.order_line_id for line in sent if line.id not in used}  # like a service
    for line in sent:
        value = used.get(line.id, inventory.uses.NOTHING).value
        spent[line.order_line_id] = spent.get(line.order_line_id, Decimal(0)) + value
    thought, actual, complete = Decimal(0), Decimal(0), True
    for one in view.lines:
        unit_cost = quoted.unit_costs[one.line.id]
        if unit_cost is None or one.line.id in unknown:
            complete = False
            continue
        thought = exact.add(thought, exact.multiply(unit_cost, one.line.quantity))
        actual = exact.add(actual, spent[one.line.id])
    thought = exact.rounded(thought, 2)
    sums = view.sums
    margins: tuple[Decimal | None, Decimal | None] = (None, None)
    if complete and sums and quoted.rate:
        paid = exact.multiply(sums.net, quoted.rate)
        margins = (sales.share_left(paid, thought), sales.share_left(paid, actual))
    return Costs(thought, actual, complete, *margins)
