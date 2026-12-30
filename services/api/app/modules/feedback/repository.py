"""SQL of feedback."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import ColumnElement, Row, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.lists import ListQuery, read_page
from app.modules.crm.service import Customer, CustomerOrder
from app.modules.feedback.models import Feedback
from app.modules.items.service import Item, Unit
from app.modules.shipping.service import Shipment, ShipmentLine

type FeedbackRow = Row[Feedback, CustomerOrder, Customer]

_WITH_ORDER = (
    select(Feedback, CustomerOrder, Customer)
    .join(
        CustomerOrder,
        (CustomerOrder.tenant_id == Feedback.tenant_id) & (CustomerOrder.id == Feedback.order_id),
    )
    .join(
        Customer,
        (Customer.tenant_id == CustomerOrder.tenant_id)
        & (Customer.id == CustomerOrder.customer_id),
    )
)


@dataclass(frozen=True)
class Goods:
    """A line of a shipment."""

    line: ShipmentLine
    shipment: Shipment
    item: Item | None
    unit_name: str


async def list_feedback(
    db: AsyncSession, conditions: Sequence[ColumnElement[bool]], query: ListQuery
) -> tuple[Sequence[FeedbackRow], int, bool]:
    return await read_page(
        db,
        _WITH_ORDER.where(*conditions),
        query,
        sortable={"code": Feedback.code, "reported_on": Feedback.reported_on},
        default_sort="-code",
        searched=[
            Feedback.code,
            Feedback.text,
            CustomerOrder.code,
            Customer.name,
            Customer.other_name,
        ],
        row_id=Feedback.id,
    )


async def by_id(
    db: AsyncSession, feedback_id: uuid.UUID, *, lock: bool = False
) -> FeedbackRow | None:
    statement = _WITH_ORDER.where(Feedback.id == feedback_id)
    if lock:
        statement = statement.with_for_update(of=Feedback)
        statement = statement.execution_options(populate_existing=True)
    return (await db.execute(statement)).one_or_none()


async def has_code(db: AsyncSession, code: str) -> bool:
    return await db.scalar(select(Feedback.id).where(Feedback.code == code)) is not None


async def codes(db: AsyncSession, *conditions: ColumnElement[bool]) -> list[str]:
    """Up to eleven: ten are shown."""
    found = select(Feedback.code).where(*conditions).order_by(Feedback.code).limit(11)
    return list((await db.scalars(found)).all())


async def goods(db: AsyncSession, line_id: uuid.UUID) -> Goods | None:
    line = ShipmentLine
    statement = (
        select(line, Shipment, Item, Unit.name)
        .join(Shipment, (Shipment.tenant_id == line.tenant_id) & (Shipment.id == line.shipment_id))
        .join(Unit, (Unit.tenant_id == line.tenant_id) & (Unit.id == line.unit_id))
        .outerjoin(Item, (Item.tenant_id == line.tenant_id) & (Item.id == line.item_id))
        .where(line.id == line_id)
    )
    row = (await db.execute(statement)).one_or_none()
    return Goods(*row) if row else None


async def shipment(db: AsyncSession, shipment_id: uuid.UUID) -> Shipment | None:
    return await db.scalar(select(Shipment).where(Shipment.id == shipment_id))
