"""What has to agree for shipments, the stock and the orders of customers (FR-INV-18)."""

from sqlalchemy import func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import checks
from app.modules.crm.service import CustomerOrder, CustomerOrderLine
from app.modules.inventory import service as inventory
from app.modules.shipping.models import Shipment, ShipmentLine


async def differences(db: AsyncSession) -> list[checks.Difference]:
    line, used = ShipmentLine, inventory.uses.totals()
    out = func.coalesce(used.c.quantity, 0)
    left = Shipment.status == "shipped"
    goods = (
        select(
            literal("shipment_goods"),
            literal("shipment"),
            Shipment.id,
            Shipment.code + " – " + line.description,
            line.quantity,
            out,
        )
        .join(line, line.shipment_id == Shipment.id)
        .outerjoin(used, used.c.line_id == line.id)
        .where(line.lot_id.is_not(None), or_(left & (out != line.quantity), ~left & (out != 0)))
        .order_by(Shipment.code, line.description)
    )
    sent = (
        select(line.order_line_id, func.sum(line.quantity).label("quantity"))
        .join(Shipment, Shipment.id == line.shipment_id)
        .where(left)
        .group_by(line.order_line_id)
        .subquery("sent")
    )
    shipped = func.coalesce(sent.c.quantity, 0)
    orders = (
        select(
            literal("shipment_order"),
            literal("customer_order"),
            CustomerOrder.id,
            CustomerOrder.code + " – " + CustomerOrderLine.description,
            shipped,
            CustomerOrderLine.shipped,
        )
        .join(CustomerOrderLine, CustomerOrderLine.order_id == CustomerOrder.id)
        .outerjoin(sent, sent.c.order_line_id == CustomerOrderLine.id)
        .where(shipped != CustomerOrderLine.shipped)
        .order_by(CustomerOrder.code, CustomerOrderLine.place)
    )
    return await checks.differences(db, goods, orders)
