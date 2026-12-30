"""What has to agree for manufacturing orders, their goods and what they make (FR-INV-18)."""

from sqlalchemy import and_, func, literal, null, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import checks
from app.modules.inventory import service as inventory
from app.modules.items.service import Item
from app.modules.manufacturing.models import ManufacturingOrder, ManufacturingPart

_KIND = literal("manufacturing_order")


async def differences(db: AsyncSession) -> list[checks.Difference]:
    order, part = ManufacturingOrder, ManufacturingPart
    held, lots = inventory.bookings.held(), inventory.expected.lots()
    used = inventory.uses.totals()
    is_open = order.status.in_(("new", "in_progress"))
    name = order.code + " – " + Item.name
    coming = (
        select(
            literal("production_goods"),
            _KIND,
            order.id,
            order.code,
            order.quantity,
            func.coalesce(lots.c.expected_quantity, 0),
        )
        .join(lots, lots.c.id == order.lot_id)
        .where(is_open, lots.c.expected_quantity.is_distinct_from(order.quantity))
        .order_by(order.code)
    )
    status = (
        select(literal("production_status"), _KIND, order.id, order.code, null(), null())
        .join(lots, lots.c.id == order.lot_id)
        .where(
            or_(
                and_(is_open, lots.c.expected_on.is_distinct_from(order.due_on)),
                and_(~is_open, lots.c.expected_quantity.is_not(None)),
                (order.status == "canceled") != (lots.c.status == "canceled"),
            )
        )
        .order_by(order.code)
    )
    has = func.coalesce(held.c.wanted, 0) + func.coalesce(used.c.quantity, 0)
    too_much = (
        select(literal("production_parts"), _KIND, order.id, name, part.quantity, has)
        .join(part, part.order_id == order.id)
        .join(Item, Item.id == part.item_id)
        .outerjoin(held, held.c.line_id == part.id)
        .outerjoin(used, used.c.line_id == part.id)
        .where(or_(has > part.quantity, and_(order.status == "canceled", has > 0)))
        .order_by(order.code, part.place)
    )
    of_nothing = (
        select(
            literal("production_item"),
            _KIND,
            held.c.order_id,
            func.coalesce(order.code, ""),
            null(),
            null(),
        )
        .distinct()
        .select_from(held)
        .outerjoin(
            part,
            and_(
                part.id == held.c.line_id,
                part.item_id == held.c.item_id,
                part.order_id == held.c.order_id,
            ),
        )
        .outerjoin(order, order.id == held.c.order_id)
        .where(held.c.order_kind == "manufacturing_order", part.id.is_(None))
    )
    makes = select(order.id).where(order.lot_id == lots.c.id, is_open).exists()
    of_nobody = (
        select(
            literal("production_lot"),
            literal("lot"),
            lots.c.id,
            lots.c.code,
            literal(0),
            lots.c.expected_quantity,
        )
        .where(lots.c.expected_quantity.is_not(None), lots.c.source == "production", ~makes)
        .order_by(lots.c.code)
    )
    return await checks.differences(db, coming, status, too_much, of_nothing, of_nobody)
