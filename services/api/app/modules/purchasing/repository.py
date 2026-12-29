"""SQL of the purchasing module."""

import uuid
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from typing import Any

from sqlalchemy import ColumnElement, Row, delete, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.lists import ListQuery, read_page
from app.modules.items.service import Item, Unit  # to join them
from app.modules.purchasing.models import PurchaseTerm, Vendor, VendorContact

# ---- vendors


async def list_vendors(
    db: AsyncSession, conditions: Sequence[ColumnElement[bool]], query: ListQuery
) -> tuple[list[Vendor], int, bool]:
    rows, total, more = await read_page(
        db,
        select(Vendor).where(*conditions),
        query,
        sortable={"code": Vendor.code, "name": func.lower(Vendor.name)},
        default_sort="code",
        searched=[
            Vendor.code,
            Vendor.name,
            Vendor.other_name,
            Vendor.tax_id,
            Vendor.phone,
            Vendor.email,
        ],
        row_id=Vendor.id,
    )
    return [row[0] for row in rows], total, more


async def vendor_by_id(
    db: AsyncSession, vendor_id: uuid.UUID, *, lock: bool = False
) -> Vendor | None:
    statement = select(Vendor).where(Vendor.id == vendor_id)
    if lock:
        statement = statement.with_for_update()
    return (await db.execute(statement)).scalar_one_or_none()


async def vendor_has_code(db: AsyncSession, code: str) -> bool:
    return (await db.execute(select(Vendor.id).where(Vendor.code == code))).first() is not None


async def contacts_of(db: AsyncSession, vendor_id: uuid.UUID) -> Sequence[VendorContact]:
    mine = select(VendorContact).where(VendorContact.vendor_id == vendor_id)
    return (await db.execute(mine.order_by(VendorContact.place))).scalars().all()


async def replace_contacts(
    db: AsyncSession, vendor_id: uuid.UUID, contacts: Sequence[Mapping[str, Any]]
) -> None:
    await db.execute(delete(VendorContact).where(VendorContact.vendor_id == vendor_id))
    if contacts:
        rows = [{**c, "vendor_id": vendor_id, "place": n} for n, c in enumerate(contacts)]
        await db.execute(insert(VendorContact), rows)


async def items_of_vendor(db: AsyncSession, vendor_id: uuid.UUID, *, limit: int) -> Sequence[Item]:
    """With a purchase term of it; those that are not deleted come first."""
    of_vendor = select(PurchaseTerm.item_id).where(PurchaseTerm.vendor_id == vendor_id)
    order = (Item.deleted_at.is_not(None), Item.code)
    statement = select(Item).where(Item.id.in_(of_vendor)).order_by(*order).limit(limit)
    return (await db.execute(statement)).scalars().all()


# ---- purchase terms; each with its item, the name of the unit, and the vendor

type TermRow = Row[PurchaseTerm, Item, str, Vendor]

_TERMS = (
    select(PurchaseTerm, Item, Unit.name, Vendor)
    .join(Item, (Item.tenant_id == PurchaseTerm.tenant_id) & (Item.id == PurchaseTerm.item_id))
    .join(Unit, (Unit.tenant_id == Item.tenant_id) & (Unit.id == Item.unit_id))
    .join(
        Vendor,
        (Vendor.tenant_id == PurchaseTerm.tenant_id) & (Vendor.id == PurchaseTerm.vendor_id),
    )
)


async def terms_of_item(db: AsyncSession, item_id: uuid.UUID) -> Sequence[TermRow]:
    return (await db.execute(_TERMS.where(PurchaseTerm.item_id == item_id))).all()


async def list_terms_of_vendor(
    db: AsyncSession, vendor_id: uuid.UUID, query: ListQuery
) -> tuple[Sequence[TermRow], int, bool]:
    return await read_page(
        db,
        _TERMS.where(PurchaseTerm.vendor_id == vendor_id, Item.deleted_at.is_(None)),
        query,
        sortable={"item_code": Item.code, "item_name": func.lower(Item.name)},
        default_sort="item_code",
        searched=[Item.code, Item.name, PurchaseTerm.vendor_part_no],
        row_id=PurchaseTerm.id,
    )


async def terms_by_item(
    db: AsyncSession, item_ids: Collection[uuid.UUID]
) -> Mapping[uuid.UUID, Sequence[PurchaseTerm]]:
    found: defaultdict[uuid.UUID, list[PurchaseTerm]] = defaultdict(list)
    statement = select(PurchaseTerm).where(PurchaseTerm.item_id.in_(item_ids))
    for term in (await db.execute(statement)).scalars():
        found[term.item_id].append(term)
    return found


async def term_by_id(db: AsyncSession, term_id: uuid.UUID, *, lock: bool = False) -> TermRow | None:
    statement = _TERMS.where(PurchaseTerm.id == term_id)
    if lock:
        statement = statement.with_for_update(of=PurchaseTerm)
    return (await db.execute(statement)).one_or_none()


async def item_by_id(db: AsyncSession, item_id: uuid.UUID, *, hold: bool = False) -> Item | None:
    """`hold`: nobody changes or deletes it until the end of the transaction."""
    statement = select(Item).where(Item.id == item_id)
    if hold:
        statement = statement.with_for_update(read=True)
    return (await db.execute(statement)).scalar_one_or_none()
