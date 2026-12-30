"""What has to agree for purchase orders and the goods that are expected (FR-PUR-03)."""

from typing import Any

from sqlalchemy import ColumnElement, Executable, and_, func, literal, null, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import checks
from app.modules.inventory import service as inventory
from app.modules.items.service import Item
from app.modules.purchasing.models import PurchaseOrder, PurchaseOrderLine

_KIND = literal("purchase_order")


async def differences(db: AsyncSession) -> list[checks.Difference]:
    order, line, lots = PurchaseOrder, PurchaseOrderLine, inventory.expected.lots()
    pieces = func.round(line.quantity * line.conversion, 4)
    day = func.coalesce(line.expected_on, order.expected_on)
    is_placed = order.status.in_(("ordered", "received"))
    is_open, has_lot = line.received_at.is_(None), line.lot_id.is_not(None)
    # An item may be kept in stock only since its goods have come: those lines have no lot.
    needs_lot = and_(is_placed, is_open, func.coalesce(Item.is_stocked, False))

    def lines(
        check: str,
        expected: ColumnElement[Any],
        found: ColumnElement[Any],
        *conditions: ColumnElement[bool],
    ) -> Executable:
        name = order.code + " – " + line.description
        return (
            select(literal(check), _KIND, order.id, name, expected, found)
            .join(line, line.order_id == order.id)
            .outerjoin(Item, Item.id == line.item_id)
            .outerjoin(lots, lots.c.id == line.lot_id)
            .where(*conditions)
            .order_by(order.code, line.place)
        )

    quantity = lots.c.expected_quantity
    other_quantity = lines(
        "purchase_goods", pieces, quantity, needs_lot, quantity.is_distinct_from(pieces)
    )
    other_day = lines(
        "purchase_day",
        day,
        lots.c.expected_on,
        needs_lot,
        lots.c.expected_on.is_not(None),
        lots.c.expected_on.is_distinct_from(day),
    )
    # nothing is to come, and still there is a lot for it
    needless = lines(
        "purchase_goods",
        literal(0),
        func.coalesce(quantity, pieces),
        has_lot,
        or_(~is_placed, and_(is_open, ~needs_lot)),
    )
    not_there = lines(
        "purchase_received",
        null(),
        null(),
        is_placed,
        ~is_open,
        has_lot,
        or_(quantity.is_not(None), lots.c.status != "received"),
    )
    all_received = (
        select(func.bool_and(~is_open)).where(line.order_id == order.id).scalar_subquery()
    )
    any_received = select(line.id).where(line.order_id == order.id, ~is_open).exists()
    status = (
        select(literal("purchase_status"), _KIND, order.id, order.code, null(), null())
        .where(
            or_(
                and_(is_placed, (order.status == "received").is_distinct_from(all_received)),
                and_(~is_placed, any_received),
            )
        )
        .order_by(order.code)
    )
    wanted = select(line.id).where(line.lot_id == lots.c.id, is_open).exists()
    of_nobody = (
        select(
            literal("purchase_lot"), literal("lot"), lots.c.id, lots.c.code, literal(0), quantity
        )
        .where(quantity.is_not(None), lots.c.source == "purchase", ~wanted)
        .order_by(lots.c.code)
    )
    return await checks.differences(
        db, other_quantity, other_day, needless, not_there, status, of_nobody
    )
