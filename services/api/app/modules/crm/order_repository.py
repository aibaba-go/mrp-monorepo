"""SQL of customer orders."""

import uuid
from collections.abc import Collection, Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, Date, Row, delete, func, insert, literal, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.lists import ListQuery, read_page
from app.modules.crm.models import (
    Customer,
    CustomerOrder,
    CustomerOrderLine,
    Quotation,
    QuotationLine,
    QuotationPrice,
    QuotationVersion,
)
from app.modules.items.service import Item, Unit

_WITH_CUSTOMER = select(CustomerOrder, Customer).join(
    Customer,
    (Customer.tenant_id == CustomerOrder.tenant_id) & (Customer.id == CustomerOrder.customer_id),
)
# What still counts: a canceled order keeps nothing from being deleted.
ALIVE = (CustomerOrder.deleted_at.is_(None), CustomerOrder.status != "canceled")


async def list_orders(
    db: AsyncSession, conditions: Sequence[ColumnElement[bool]], query: ListQuery
) -> tuple[Sequence[Row[CustomerOrder, Customer]], int, bool]:
    never = literal(date.max, Date)
    return await read_page(
        db,
        _WITH_CUSTOMER.where(*conditions),
        query,
        sortable={
            "code": CustomerOrder.code,
            "deliver_on": func.coalesce(CustomerOrder.deliver_on, never),
        },
        default_sort="-code",
        searched=[
            CustomerOrder.code,
            CustomerOrder.customer_reference,
            Customer.name,
            Customer.other_name,
        ],
        row_id=CustomerOrder.id,
    )


async def order_by_id(
    db: AsyncSession, order_id: uuid.UUID, *, lock: bool = False
) -> tuple[CustomerOrder, Customer, str | None] | None:
    """With the number of its quotation."""
    statement = (
        _WITH_CUSTOMER.add_columns(Quotation.code)
        .outerjoin(
            Quotation,
            (Quotation.tenant_id == CustomerOrder.tenant_id)
            & (Quotation.id == CustomerOrder.quotation_id),
        )
        .where(CustomerOrder.id == order_id)
    )
    if lock:
        statement = statement.with_for_update(of=CustomerOrder)
        statement = statement.execution_options(populate_existing=True)
    row = (await db.execute(statement)).one_or_none()
    return (row[0], row[1], row[2]) if row else None


async def order_has_code(db: AsyncSession, code: str) -> bool:
    found = await db.execute(select(CustomerOrder.id).where(CustomerOrder.code == code))
    return found.first() is not None


async def orders_where(
    db: AsyncSession, *conditions: ColumnElement[bool]
) -> Sequence[Row[CustomerOrder, Customer]]:
    """Up to eleven: ten are shown."""
    statement = _WITH_CUSTOMER.where(*conditions).order_by(CustomerOrder.code).limit(11)
    return (await db.execute(statement)).all()


def has_line(condition: ColumnElement[bool]) -> ColumnElement[bool]:
    return CustomerOrder.id.in_(select(CustomerOrderLine.order_id).where(condition))


async def lines_of(
    db: AsyncSession, order_id: uuid.UUID
) -> list[tuple[CustomerOrderLine, Item | None, str]]:
    statement = (
        select(CustomerOrderLine, Item, Unit.name)
        .join(
            Unit,
            (Unit.tenant_id == CustomerOrderLine.tenant_id)
            & (Unit.id == CustomerOrderLine.unit_id),
        )
        .outerjoin(
            Item,
            (Item.tenant_id == CustomerOrderLine.tenant_id)
            & (Item.id == CustomerOrderLine.item_id),
        )
        .where(CustomerOrderLine.order_id == order_id)
        .order_by(CustomerOrderLine.place)
        .execution_options(populate_existing=True)
    )
    rows = (await db.execute(statement)).all()
    return [(line, item, unit_name) for line, item, unit_name in rows]


async def save_lines(
    db: AsyncSession,
    order_id: uuid.UUID,
    lines: Sequence[Mapping[str, Any]],
    present: Sequence[CustomerOrderLine] = (),
) -> None:
    """Those with an ID stay the same lines, with the BOM they have while the item is the same;
    those that are left out go."""
    placed = [{**line, "place": place} for place, line in enumerate(lines)]
    kept = {line["id"]: line for line in placed if line["id"] is not None}
    if gone := [line.id for line in present if line.id not in kept]:
        await db.execute(delete(CustomerOrderLine).where(CustomerOrderLine.id.in_(gone)))
    for line in present:
        wanted = kept.get(line.id)
        if wanted is None:
            continue
        if wanted["item_id"] != line.item_id:
            line.bom_id = line.bom_revision = None
        for name, value in wanted.items():
            if getattr(line, name) != value:  # writes nothing for those that stay as they are
                setattr(line, name, value)
    await db.flush()
    new = [
        {name: value for name, value in line.items() if name != "id"} | {"order_id": order_id}
        for line in placed
        if line["id"] is None
    ]
    if new:
        await db.execute(insert(CustomerOrderLine), new)


async def quoted_boms(
    db: AsyncSession, quotation_id: uuid.UUID, number: int
) -> dict[uuid.UUID, tuple[uuid.UUID, int]]:
    """By item: the BOM and its version that a version of a quotation was worked out with."""
    statement = (
        select(QuotationLine.item_id, QuotationLine.bom_id, QuotationLine.bom_revision)
        .join(
            QuotationVersion,
            (QuotationVersion.tenant_id == QuotationLine.tenant_id)
            & (QuotationVersion.id == QuotationLine.version_id),
        )
        .where(
            QuotationVersion.quotation_id == quotation_id,
            QuotationVersion.number == number,
            QuotationLine.item_id.is_not(None),
            QuotationLine.bom_id.is_not(None),
        )
    )
    rows = (await db.execute(statement)).all()
    return {item: (bom, revision) for item, bom, revision in rows if item and bom and revision}


async def quoted_costs(
    db: AsyncSession, quotation_id: uuid.UUID, number: int
) -> Sequence[
    Row[uuid.UUID | None, str, Decimal, Decimal | None, bool | None, Decimal | None, str]
]:
    """Of what the customer has chosen in this version, as it was when that was sent."""
    line, price, version = QuotationLine, QuotationPrice, QuotationVersion
    statement = (
        select(
            line.item_id,
            line.description,
            price.quantity,
            price.unit_cost,
            price.cost_complete,
            version.exchange_rate,
            version.currency,
        )
        .join(version, (version.tenant_id == line.tenant_id) & (version.id == line.version_id))
        .join(price, (price.tenant_id == line.tenant_id) & (price.line_id == line.id))
        .where(version.quotation_id == quotation_id, version.number == number, price.chosen)
        .order_by(line.place, price.place)
    )
    return (await db.execute(statement)).all()


async def set_goods(
    db: AsyncSession,
    order_id: uuid.UUID,
    *,
    booked: bool,
    ready: bool,
    shipped: bool | None = None,
) -> None:
    """Without another version: somebody who edits the order meanwhile has no conflict."""
    values: dict[str, Any] = {"goods_booked": booked, "goods_ready": ready}
    if shipped is not None:
        # whatever was closed has more to come now
        values |= {"is_shipped": shipped, "closed_at": None}
    statement = update(CustomerOrder).where(CustomerOrder.id == order_id).values(values)
    await db.execute(statement.execution_options(synchronize_session=False))


async def codes(db: AsyncSession, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    found = select(CustomerOrder.id, CustomerOrder.code).where(CustomerOrder.id.in_(ids))
    return {order_id: code for order_id, code in (await db.execute(found)).all()}


async def goods_of_orders(
    db: AsyncSession, order_ids: Collection[uuid.UUID]
) -> Sequence[Row[uuid.UUID, uuid.UUID, Decimal]]:
    """(order, line, quantity that is still to be shipped) of each line with an item that is kept
    in stock."""
    left = CustomerOrderLine.quantity - CustomerOrderLine.shipped
    statement = (
        select(CustomerOrderLine.order_id, CustomerOrderLine.id, left)
        .join(
            Item,
            (Item.tenant_id == CustomerOrderLine.tenant_id)
            & (Item.id == CustomerOrderLine.item_id),
        )
        .where(CustomerOrderLine.order_id.in_(order_ids), Item.is_stocked)
    )
    return (await db.execute(statement)).all()


async def confirmed_with(db: AsyncSession, item_id: uuid.UUID) -> set[uuid.UUID]:
    uses = has_line(CustomerOrderLine.item_id == item_id)
    found = select(CustomerOrder.id).where(CustomerOrder.status == "confirmed", uses)
    return set((await db.execute(found)).scalars())


async def lock(db: AsyncSession, order_ids: Collection[uuid.UUID]) -> Sequence[CustomerOrder]:
    """In one order for everybody."""
    statement = (
        select(CustomerOrder)
        .where(CustomerOrder.id.in_(order_ids))
        .order_by(CustomerOrder.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return (await db.execute(statement)).scalars().all()


def touch(order: CustomerOrder) -> None:
    """Raises the version although no field of its own has changed."""
    flag_modified(order, "status")
