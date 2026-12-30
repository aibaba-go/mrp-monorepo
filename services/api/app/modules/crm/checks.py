"""What has to agree for customer orders and the goods that are booked for them (INV-07,
BR-SAL-008)."""

from sqlalchemy import Text, and_, cast, func, literal, null, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import checks
from app.modules.crm.models import CustomerOrder, CustomerOrderLine
from app.modules.inventory import service as inventory
from app.modules.items.service import Item

_KIND = literal("customer_order")


async def differences(db: AsyncSession) -> list[checks.Difference]:
    order, line, held = CustomerOrder, CustomerOrderLine, inventory.bookings.held()
    left = line.quantity - line.shipped
    needs = (
        select(
            line.order_id,
            func.bool_and(left <= func.coalesce(held.c.booked, 0)).label("booked"),
            func.bool_and(left <= func.coalesce(held.c.there, 0)).label("ready"),
        )
        .join(Item, and_(Item.id == line.item_id, Item.is_stocked))
        .outerjoin(held, held.c.line_id == line.id)
        .group_by(line.order_id)
        .subquery("needs")
    )
    too_much = (
        select(
            literal("order_booked"),
            _KIND,
            order.id,
            order.code + " – " + line.description,
            left,
            held.c.wanted,
        )
        .join(line, line.order_id == order.id)
        .join(held, held.c.line_id == line.id)
        .where(held.c.wanted > left)
        .order_by(order.code, line.place)
    )
    # also when there is no such order: bookings have no foreign key to orders
    name = func.coalesce(order.code, cast(held.c.order_id, Text))
    same_line = and_(
        line.id == held.c.line_id,
        line.item_id == held.c.item_id,
        line.order_id == held.c.order_id,
    )
    of_nothing = (
        select(literal("order_item"), _KIND, held.c.order_id, name, null(), null())
        .distinct()
        .select_from(held)
        .outerjoin(line, same_line)
        .outerjoin(order, order.id == held.c.order_id)
        .where(line.id.is_(None), held.c.order_kind == "customer_order")
        .order_by(name)
    )
    booked = func.coalesce(needs.c.booked, False)
    ready = func.coalesce(needs.c.ready, False)
    of_order = line.order_id == order.id
    all_shipped = (
        select(func.bool_and(line.shipped >= line.quantity) & func.bool_or(line.shipped > 0))
        .where(of_order)
        .scalar_subquery()
    )
    status = (
        select(literal("order_status"), _KIND, order.id, order.code, null(), null())
        .outerjoin(needs, needs.c.order_id == order.id)
        .where(
            order.status == "confirmed",
            or_(
                order.goods_booked != booked,
                order.goods_ready != ready,
                order.is_shipped != all_shipped,
            ),
        )
        .order_by(order.code)
    )
    has_goods = select(held.c.order_id).where(held.c.order_id == order.id).exists()
    not_released = (
        select(literal("order_released"), _KIND, order.id, order.code, null(), null())
        .where(
            order.status != "confirmed",
            or_(order.goods_booked, order.goods_ready, order.is_shipped, has_goods),
        )
        .order_by(order.code)
    )
    return await checks.differences(db, too_much, of_nothing, status, not_released)
