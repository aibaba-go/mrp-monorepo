"""SQL of shipments."""

import uuid
from collections.abc import Collection, Sequence
from datetime import datetime
from decimal import Decimal

from sqlalchemy import ColumnElement, Row, and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.lists import ListQuery, read_page
from app.modules.crm.service import Customer, CustomerOrder
from app.modules.inventory import service as inventory
from app.modules.items.service import Item, Unit
from app.modules.shipping.models import Shipment, ShipmentLine

type ShipmentRow = Row[Shipment, CustomerOrder, Customer]
type LineRow = tuple[ShipmentLine, Item | None, str]

_WITH_ORDER = (
    select(Shipment, CustomerOrder, Customer)
    .join(
        CustomerOrder,
        (CustomerOrder.tenant_id == Shipment.tenant_id) & (CustomerOrder.id == Shipment.order_id),
    )
    .join(
        Customer,
        (Customer.tenant_id == CustomerOrder.tenant_id)
        & (Customer.id == CustomerOrder.customer_id),
    )
)


async def list_shipments(
    db: AsyncSession, conditions: Sequence[ColumnElement[bool]], query: ListQuery
) -> tuple[Sequence[ShipmentRow], int, bool]:
    return await read_page(
        db,
        _WITH_ORDER.where(*conditions),
        query,
        sortable={"code": Shipment.code, "ship_on": Shipment.ship_on},
        default_sort="-code",
        searched=[
            Shipment.code,
            Shipment.tracking_no,
            CustomerOrder.code,
            CustomerOrder.customer_reference,
            Customer.name,
            Customer.other_name,
        ],
        row_id=Shipment.id,
    )


async def shipment_by_id(
    db: AsyncSession, shipment_id: uuid.UUID, *, lock: bool = False
) -> ShipmentRow | None:
    statement = _WITH_ORDER.where(Shipment.id == shipment_id)
    if lock:
        statement = statement.with_for_update(of=Shipment)
        statement = statement.execution_options(populate_existing=True)
    return (await db.execute(statement)).one_or_none()


async def shipment_has_code(db: AsyncSession, code: str) -> bool:
    found = await db.execute(select(Shipment.id).where(Shipment.code == code))
    return found.first() is not None


async def codes(db: AsyncSession, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    found = select(Shipment.id, Shipment.code).where(Shipment.id.in_(ids))
    return {one: code for one, code in (await db.execute(found)).all()}


async def codes_with(db: AsyncSession, *conditions: ColumnElement[bool]) -> list[str]:
    """Of up to eleven shipments with such a line: ten are shown."""
    mine = (ShipmentLine.tenant_id == Shipment.tenant_id, ShipmentLine.shipment_id == Shipment.id)
    found = select(Shipment.code).join(ShipmentLine, and_(*mine)).where(*conditions).distinct()
    return list((await db.scalars(found.order_by(Shipment.code).limit(11))).all())


async def open_of_order(db: AsyncSession, order_id: uuid.UUID) -> list[str]:
    mine = (Shipment.order_id == order_id, Shipment.status == "new")
    found = select(Shipment.code).where(*mine).order_by(Shipment.code).limit(11)
    return list((await db.scalars(found)).all())


async def of_order(db: AsyncSession, order_id: uuid.UUID) -> Sequence[Shipment]:
    """All but the canceled ones."""
    mine = (Shipment.order_id == order_id, Shipment.status != "canceled")
    return (await db.scalars(select(Shipment).where(*mine).order_by(Shipment.code))).all()


async def sent_lines(
    db: AsyncSession, order_id: uuid.UUID
) -> Sequence[Row[ShipmentLine, datetime]]:
    """What has left of an order: (line, when)."""
    statement = (
        select(ShipmentLine, Shipment.shipped_at)
        .join(
            Shipment,
            (Shipment.tenant_id == ShipmentLine.tenant_id)
            & (Shipment.id == ShipmentLine.shipment_id),
        )
        .where(Shipment.order_id == order_id, Shipment.shipped_at.is_not(None))
    )
    return (await db.execute(statement)).all()  # pyright: ignore[reportReturnType] -- not empty


async def orders_with_lots(
    db: AsyncSession, lot_ids: Collection[uuid.UUID], but: uuid.UUID
) -> Sequence[Row[CustomerOrder, Customer]]:
    """Other orders that have got something of these lots; at most 100."""
    got = (
        select(Shipment.order_id)
        .join(
            ShipmentLine,
            (ShipmentLine.tenant_id == Shipment.tenant_id)
            & (ShipmentLine.shipment_id == Shipment.id),
        )
        .where(Shipment.status == "shipped", ShipmentLine.lot_id.in_(lot_ids))
    )
    statement = (
        select(CustomerOrder, Customer)
        .join(
            Customer,
            (Customer.tenant_id == CustomerOrder.tenant_id)
            & (Customer.id == CustomerOrder.customer_id),
        )
        .where(CustomerOrder.id.in_(got), CustomerOrder.id != but)
        .order_by(CustomerOrder.code)
        .limit(100)
    )
    return (await db.execute(statement)).all()


async def lines_of(db: AsyncSession, shipment_id: uuid.UUID) -> list[LineRow]:
    line = ShipmentLine
    statement = (
        select(line, Item, Unit.name)
        .join(Unit, (Unit.tenant_id == line.tenant_id) & (Unit.id == line.unit_id))
        .outerjoin(Item, (Item.tenant_id == line.tenant_id) & (Item.id == line.item_id))
        .where(line.shipment_id == shipment_id)
        .order_by(line.description, line.id)
        .execution_options(populate_existing=True)
    )
    return [(one, item, unit) for one, item, unit in (await db.execute(statement)).all()]


async def held(
    db: AsyncSession, order_ids: Collection[uuid.UUID], but: uuid.UUID | None = None
) -> dict[tuple[uuid.UUID, uuid.UUID | None], Decimal]:
    """What shipments that were not sent yet have of each line and lot, except for one of them."""
    statement = (
        select(ShipmentLine.order_line_id, ShipmentLine.lot_id, func.sum(ShipmentLine.quantity))
        .join(
            Shipment,
            (Shipment.tenant_id == ShipmentLine.tenant_id)
            & (Shipment.id == ShipmentLine.shipment_id),
        )
        .where(Shipment.order_id.in_(order_ids), Shipment.status == "new")
        .group_by(ShipmentLine.order_line_id, ShipmentLine.lot_id)
    )
    if but is not None:
        statement = statement.where(Shipment.id != but)
    return {
        (line_id, lot_id): quantity
        for line_id, lot_id, quantity in (await db.execute(statement)).all()
        if line_id is not None
    }


async def orders_with_goods(
    db: AsyncSession,
) -> Sequence[Row[CustomerOrder, Customer, uuid.UUID, Decimal]]:
    """Confirmed orders with goods that are there: (order, customer, line, how many); the most
    urgent first."""
    goods = inventory.bookings.held()
    statement = (
        select(CustomerOrder, Customer, goods.c.line_id, goods.c.there)
        .join(goods, goods.c.order_id == CustomerOrder.id)
        .join(
            Customer,
            (Customer.tenant_id == CustomerOrder.tenant_id)
            & (Customer.id == CustomerOrder.customer_id),
        )
        .where(CustomerOrder.status == "confirmed", goods.c.there > 0)
        .order_by(CustomerOrder.deliver_on.asc().nulls_last(), CustomerOrder.code)
    )
    return (await db.execute(statement)).all()


def touch(shipment: Shipment) -> None:
    """Raises the version although no field of its own has changed."""
    flag_modified(shipment, "status")
