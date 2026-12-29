"""SQL of the crm module."""

import uuid
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Any

from sqlalchemy import ColumnElement, Date, Row, delete, func, insert, literal, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.lists import ListQuery, read_page
from app.modules.crm.models import (
    Customer,
    CustomerAddress,
    CustomerContact,
    Inquiry,
    InquiryLine,
    Interaction,
)
from app.modules.items.service import Item, Unit

type Part = CustomerAddress | CustomerContact

_LAST_NOTE = (
    select(func.left(Interaction.text, 300))
    .where(Interaction.tenant_id == Customer.tenant_id, Interaction.customer_id == Customer.id)
    .order_by(Interaction.happened_at.desc(), Interaction.id.desc())
    .limit(1)
    .correlate(Customer)
    .scalar_subquery()
)


async def list_customers(
    db: AsyncSession, conditions: Sequence[ColumnElement[bool]], query: ListQuery
) -> tuple[Sequence[Row[Customer, str | None]], int, bool]:
    """(customer, beginning of its last note)"""
    never = literal(date.max, Date)
    return await read_page(
        db,
        select(Customer, _LAST_NOTE).where(*conditions),
        query,
        sortable={
            "code": Customer.code,
            "name": func.lower(Customer.name),
            "next_contact_on": func.coalesce(Customer.next_contact_on, never),
        },
        default_sort="name",
        searched=[
            Customer.code,
            Customer.name,
            Customer.other_name,
            Customer.tax_id,
            Customer.phone,
            Customer.email,
        ],
        row_id=Customer.id,
    )


async def customer_by_id(
    db: AsyncSession, customer_id: uuid.UUID, *, lock: bool = False
) -> Customer | None:
    statement = select(Customer).where(Customer.id == customer_id)
    if lock:
        statement = statement.with_for_update()
    return (await db.execute(statement)).scalar_one_or_none()


async def customer_has_code(db: AsyncSession, code: str) -> bool:
    return (await db.execute(select(Customer.id).where(Customer.code == code))).first() is not None


async def parts_of[P: Part](db: AsyncSession, kind: type[P], customer_id: uuid.UUID) -> Sequence[P]:
    statement = select(kind).where(kind.customer_id == customer_id).order_by(kind.place)
    return (await db.execute(statement)).scalars().all()


async def replace_parts(
    db: AsyncSession, kind: type[Part], customer_id: uuid.UUID, parts: Sequence[Mapping[str, Any]]
) -> None:
    await db.execute(delete(kind).where(kind.customer_id == customer_id))
    if parts:
        rows = [{**p, "customer_id": customer_id, "place": n} for n, p in enumerate(parts)]
        await db.execute(insert(kind), rows)


async def list_contacts(
    db: AsyncSession, query: ListQuery
) -> tuple[Sequence[Row[CustomerContact, Customer]], int, bool]:
    return await read_page(
        db,
        select(CustomerContact, Customer)
        .join(
            Customer,
            (Customer.tenant_id == CustomerContact.tenant_id)
            & (Customer.id == CustomerContact.customer_id),
        )
        .where(Customer.deleted_at.is_(None)),
        query,
        sortable={
            "name": func.lower(CustomerContact.name),
            "customer": func.lower(Customer.name),
        },
        default_sort="name",
        searched=[
            CustomerContact.name,
            CustomerContact.job_title,
            CustomerContact.phone,
            CustomerContact.email,
            Customer.name,
        ],
        row_id=CustomerContact.id,
    )


# ---- interactions


async def list_interactions(
    db: AsyncSession, customer_id: uuid.UUID, query: ListQuery
) -> tuple[list[Interaction], int, bool]:
    rows, total, more = await read_page(
        db,
        select(Interaction).where(Interaction.customer_id == customer_id),
        query,
        sortable={"happened_at": Interaction.happened_at},
        default_sort="-happened_at",
        searched=[Interaction.text, Interaction.contact_name, Interaction.author_name],
        row_id=Interaction.id,
    )
    return [row[0] for row in rows], total, more


async def interaction_by_id(
    db: AsyncSession, interaction_id: uuid.UUID, *, lock: bool = False
) -> Interaction | None:
    statement = select(Interaction).where(Interaction.id == interaction_id)
    if lock:
        # as it is now, not as an earlier statement has read it
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return (await db.execute(statement)).scalar_one_or_none()


async def last_contact(db: AsyncSession, customer_id: uuid.UUID) -> datetime | None:
    newest = select(func.max(Interaction.happened_at))
    return (await db.execute(newest.where(Interaction.customer_id == customer_id))).scalar_one()


async def set_last_contact(db: AsyncSession, customer_id: uuid.UUID, at: datetime | None) -> None:
    """A statement of its own does not raise the version."""
    await db.execute(update(Customer).where(Customer.id == customer_id).values(last_contact_at=at))


# ---- inquiries

_WITH_CUSTOMER = select(Inquiry, Customer).join(
    Customer,
    (Customer.tenant_id == Inquiry.tenant_id) & (Customer.id == Inquiry.customer_id),
)


async def list_inquiries(
    db: AsyncSession, conditions: Sequence[ColumnElement[bool]], query: ListQuery
) -> tuple[Sequence[Row[Inquiry, Customer]], int, bool]:
    return await read_page(
        db,
        _WITH_CUSTOMER.where(*conditions),
        query,
        sortable={
            "code": Inquiry.code,
            "received_on": Inquiry.received_on,
            "wanted_on": func.coalesce(Inquiry.wanted_on, literal(date.max, Date)),
        },
        default_sort="-received_on",
        searched=[
            Inquiry.code,
            Inquiry.title,
            Inquiry.customer_reference,
            Customer.name,
            Customer.other_name,
        ],
        row_id=Inquiry.id,
    )


async def inquiry_by_id(
    db: AsyncSession, inquiry_id: uuid.UUID, *, lock: bool = False
) -> Row[Inquiry, Customer] | None:
    statement = _WITH_CUSTOMER.where(Inquiry.id == inquiry_id)
    if lock:
        statement = statement.with_for_update(of=Inquiry)
        statement = statement.execution_options(populate_existing=True)
    return (await db.execute(statement)).one_or_none()


async def inquiry_has_code(db: AsyncSession, code: str) -> bool:
    return (await db.execute(select(Inquiry.id).where(Inquiry.code == code))).first() is not None


def asks_for(item_id: uuid.UUID) -> ColumnElement[bool]:
    return Inquiry.id.in_(select(InquiryLine.inquiry_id).where(InquiryLine.item_id == item_id))


def counts_in(unit_id: uuid.UUID) -> ColumnElement[bool]:
    return Inquiry.id.in_(select(InquiryLine.inquiry_id).where(InquiryLine.unit_id == unit_id))


async def inquiries_where(
    db: AsyncSession, condition: ColumnElement[bool], *, limit: int, deleted: bool = False
) -> Sequence[Inquiry]:
    state = Inquiry.deleted_at.is_not(None) if deleted else Inquiry.deleted_at.is_(None)
    statement = select(Inquiry).where(condition, state)
    return (await db.execute(statement.order_by(Inquiry.code).limit(limit))).scalars().all()


async def lines_of(
    db: AsyncSession, inquiry_id: uuid.UUID
) -> list[tuple[InquiryLine, Item | None, str]]:
    statement = (
        select(InquiryLine, Item, Unit.name)
        .join(Unit, (Unit.tenant_id == InquiryLine.tenant_id) & (Unit.id == InquiryLine.unit_id))
        .outerjoin(
            Item, (Item.tenant_id == InquiryLine.tenant_id) & (Item.id == InquiryLine.item_id)
        )
        .where(InquiryLine.inquiry_id == inquiry_id)
        .order_by(InquiryLine.place)
        .execution_options(populate_existing=True)
    )
    rows = (await db.execute(statement)).all()
    return [(line, item, unit_name) for line, item, unit_name in rows]


async def save_lines(
    db: AsyncSession,
    inquiry_id: uuid.UUID,
    lines: Sequence[Mapping[str, Any]],
    present: Sequence[InquiryLine] = (),
) -> None:
    """Those with an ID stay the same lines; those that are left out go."""
    placed = [{**line, "place": place} for place, line in enumerate(lines)]
    kept = {line["id"]: line for line in placed if line["id"] is not None}
    if gone := [line.id for line in present if line.id not in kept]:
        await db.execute(delete(InquiryLine).where(InquiryLine.id.in_(gone)))
    for line in present:
        for name, value in kept.get(line.id, {}).items():
            if getattr(line, name) != value:  # writes nothing for those that stay as they are
                setattr(line, name, value)
    await db.flush()
    new = [
        {name: value for name, value in line.items() if name != "id"} | {"inquiry_id": inquiry_id}
        for line in placed
        if line["id"] is None
    ]
    if new:
        await db.execute(insert(InquiryLine), new)


def touch(inquiry: Inquiry) -> None:
    """Raises the version although no field of its own has changed."""
    flag_modified(inquiry, "title")
