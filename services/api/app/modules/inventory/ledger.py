"""The lock of the goods of an item, and the ledger (A-01, BR-INV-017)."""

import uuid
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.action_log import record
from app.core.actor import actor_var
from app.core.clock import utcnow
from app.core.errors import uses_deleted, wrong
from app.modules.inventory import repository
from app.modules.inventory.models import Location, Lot, StockMove

# The numbers of documents that later modules have, by kind; `main.py` introduces them.
type Names = Callable[[AsyncSession, Collection[uuid.UUID]], Awaitable[dict[uuid.UUID, str]]]
_names: dict[str, Names] = {}


def name_documents(kind: str, names: Names) -> None:
    _names[kind] = names


async def document_names(
    db: AsyncSession, documents: Collection[tuple[str, uuid.UUID]]
) -> dict[uuid.UUID, str]:
    found: dict[uuid.UUID, str] = {}
    for kind, names in _names.items():
        if ids := {document_id for of, document_id in documents if of == kind}:
            found |= await names(db, ids)
    return found


async def lock_items(db: AsyncSession, ids: Collection[uuid.UUID]) -> None:
    """Until the end of the transaction nobody else changes the stock of these items. All of them
    at once, as the order keeps two transactions from waiting for each other (A-01)."""
    for item_id in sorted(ids):
        key = func.hashtextextended(str(item_id), 0)
        await db.execute(select(func.pg_advisory_xact_lock(key)))


@dataclass(frozen=True)
class Reason:
    name: str
    document: tuple[str, uuid.UUID] | None = None


def note(
    db: AsyncSession,
    lot: Lot,
    quantity: Decimal,
    value: Decimal,
    reason: Reason,
    *,
    at: datetime | None = None,
) -> None:
    kind, document_id = reason.document or (None, None)
    actor = actor_var.get()
    db.add(
        StockMove(
            lot_id=lot.id,
            item_id=lot.item_id,
            location_id=lot.location_id,
            moved_at=at or utcnow(),
            quantity=quantity,
            value=value,
            reason=reason.name,
            document_kind=kind,
            document_id=document_id,
            actor_kind=actor.kind,
            actor_name=actor.name,
        )
    )


async def hold_place(db: AsyncSession, location_id: uuid.UUID) -> Location:
    """Where goods are put: nobody deletes it until the end of the transaction."""
    found = await repository.location_by_id(db, location_id)
    if found is None:
        raise wrong("location_id")
    if found.deleted_at is not None:
        raise uses_deleted([found.code])
    return found


def take_out(
    db: AsyncSession,
    lot: Lot,
    quantity: Decimal,
    value: Decimal,
    reason: Reason,
    *,
    at: datetime | None = None,
) -> None:
    """Out of the lot, which has that much; below 0: back into it."""
    lot.quantity_consumed += quantity
    lot.remaining_value -= value
    note(db, lot, -quantity, -value, reason, at=at)


async def place_again(db: AsyncSession, lot: Lot) -> None:
    """Goods come back into a lot that was empty: the place may have been deleted since. Then it is
    there again, or the one that has its number now takes them."""
    place = await repository.location_by_id(db, lot.location_id, lock=True)
    assert place is not None  # rows of locations stay
    if place.deleted_at is None:
        return
    if other := await repository.location_by_code(db, place.code, hold=True):
        lot.location_id = other.id
        return
    place.deleted_at = None
    await record(db, "restore", "location", place.id, place.code)
