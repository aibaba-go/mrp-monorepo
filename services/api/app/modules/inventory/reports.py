"""What there is and was, and what has changed it (FR-INV-01, 10, 11, 12). Only reads."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import ColumnElement, Subquery, and_, false, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.access import Access
from app.core.clock import ZONE, local_today
from app.core.errors import wrong
from app.core.lists import Column, ListQuery, read_page, search_condition
from app.domain import inventory as rules
from app.domain import search
from app.modules.inventory.ledger import document_names
from app.modules.inventory.models import (
    REMAINING,
    Booking,
    Location,
    Lot,
    StockMove,
    WriteOff,
)
from app.modules.inventory.service import may_see_costs
from app.modules.items import service as items

type Database = async_sessionmaker[AsyncSession]


def _start_of(day: date) -> datetime:
    return datetime.combine(max(day, date(1900, 1, 1)), time(), ZONE)


def _end_of(day: date) -> datetime:
    """The beginning of the next one; nothing has happened after today."""
    return _start_of(min(day, local_today()) + timedelta(days=1))


# ---- stock by item


@dataclass(frozen=True)
class Level:
    item: items.Item
    group_name: str
    unit_name: str
    on_hand: Decimal
    value: Decimal
    booked: Decimal  # of what is there
    missing: Decimal
    expected: Decimal
    expected_booked: Decimal

    @property
    def available(self) -> Decimal:
        """BR-INV-003; below zero: more is promised than there is."""
        return self.on_hand - self.booked - self.missing

    @property
    def projected(self) -> Decimal:
        """Available when all that is expected has come (BR-INV-004)."""
        return self.available + self.expected - self.expected_booked

    @property
    def average_cost(self) -> Decimal:
        return rules.average_cost(self.on_hand, self.value)


@dataclass(frozen=True)
class LevelFilter:
    group_id: uuid.UUID | None = None
    location_id: uuid.UUID | None = None
    item_id: uuid.UUID | None = None
    on: date | None = None  # at the end of that day; None: now
    also_empty: bool = False


@dataclass(frozen=True)
class Levels:
    rows: list[Level]
    total: int
    more: bool
    value: Decimal  # of all that the filters find, not only of this page


def is_present(wanted: LevelFilter) -> bool:
    return wanted.on is None or wanted.on == local_today()


def _bookings(wanted: LevelFilter) -> Subquery:
    """(item, booked, missing, booked of what is expected) at present; only what is there has a
    place."""

    def total(condition: ColumnElement[bool]) -> ColumnElement[Decimal]:
        return func.coalesce(func.sum(Booking.quantity).filter(condition), 0)

    there = and_(Booking.lot_id.is_not(None), Lot.expected_quantity.is_(None))
    statement = select(
        Booking.item_id,
        total(there).label("booked"),
        total(Booking.lot_id.is_(None)).label("missing"),
        total(Lot.expected_quantity.is_not(None)).label("expected_booked"),
    ).outerjoin(Lot, (Lot.tenant_id == Booking.tenant_id) & (Lot.id == Booking.lot_id))
    if wanted.location_id is not None:
        statement = statement.where(there, Lot.location_id == wanted.location_id)
    return statement.group_by(Booking.item_id).subquery()


def _expected(wanted: LevelFilter) -> Subquery:
    """(item, expected); nothing of it is at a location."""
    statement = select(Lot.item_id, func.sum(Lot.expected_quantity).label("expected")).where(
        Lot.expected_quantity.is_not(None)
    )
    if wanted.location_id is not None:
        statement = statement.where(false())
    return statement.group_by(Lot.item_id).subquery()


def _stock(wanted: LevelFilter) -> Subquery:
    """(item, on hand, value), now from the lots, for an earlier day from the ledger."""
    if is_present(wanted):
        now = select(
            Lot.item_id,
            func.sum(REMAINING).label("on_hand"),
            func.sum(Lot.remaining_value).label("value"),
        ).where(REMAINING > 0)
        if wanted.location_id is not None:
            now = now.where(Lot.location_id == wanted.location_id)
        return now.group_by(Lot.item_id).subquery()
    assert wanted.on is not None  # as it is not the present
    if wanted.on > local_today():
        raise wrong("on", "in_future")
    then = select(
        StockMove.item_id,
        func.sum(StockMove.quantity).label("on_hand"),
        func.sum(StockMove.value).label("value"),
    ).where(StockMove.moved_at < _end_of(wanted.on))
    if wanted.location_id is not None:
        then = then.where(StockMove.location_id == wanted.location_id)
    return then.group_by(StockMove.item_id).subquery()


async def stock_levels(
    database: Database, reader: Access, query: ListQuery, wanted: LevelFilter
) -> Levels:
    item, group, unit = items.Item, items.ItemGroup, items.Unit
    stock = _stock(wanted)
    on_hand, value = func.coalesce(stock.c.on_hand, 0), func.coalesce(stock.c.value, 0)
    booked = missing = expected_booked = coming = literal(0)
    promised, expected = _bookings(wanted), _expected(wanted)
    if is_present(wanted):
        booked = func.coalesce(promised.c.booked, 0)
        missing = func.coalesce(promised.c.missing, 0)
        expected_booked = func.coalesce(promised.c.expected_booked, 0)
        coming = func.coalesce(expected.c.expected, 0)
    shown = [on_hand != 0, missing != 0, coming != 0]
    if wanted.also_empty:
        shown.append(and_(item.is_stocked, item.state == "active", item.deleted_at.is_(None)))
    conditions: list[ColumnElement[bool]] = [or_(*shown)]
    if wanted.group_id is not None:
        conditions.append(item.group_id == wanted.group_id)
    if wanted.item_id is not None:
        conditions.append(item.id == wanted.item_id)
    sortable: dict[str, Column] = {
        "code": item.code,
        "name": func.lower(item.name),
        "on_hand": on_hand,
        "available": on_hand - booked - missing,
        "projected": on_hand - booked - missing + coming - expected_booked,
    }
    if may_see_costs(reader):  # the order tells about the values as well
        sortable["value"] = value
    searched = [item.code, item.name, item.barcode]
    statement = (
        select(
            item, group.name, unit.name, on_hand, value, booked, missing, coming, expected_booked
        )
        .join(group, (group.tenant_id == item.tenant_id) & (group.id == item.group_id))
        .join(unit, (unit.tenant_id == item.tenant_id) & (unit.id == item.unit_id))
        .outerjoin(stock, stock.c.item_id == item.id)
        .where(*conditions)
    )
    if is_present(wanted):
        statement = statement.outerjoin(promised, promised.c.item_id == item.id)
        statement = statement.outerjoin(expected, expected.c.item_id == item.id)
    node = search.parse((query.q or "").replace("\0", ""))
    found = statement if node is None else statement.where(search_condition(node, searched))
    async with database.begin() as db:
        rows, total, more = await read_page(
            db,
            statement,
            query,
            sortable=sortable,
            default_sort="code",
            searched=searched,
            row_id=item.id,
        )
        whole = found.with_only_columns(func.coalesce(func.sum(value), 0))
        everything = (await db.execute(whole)).scalar_one()
    return Levels([Level(*row) for row in rows], total, more, everything)


# ---- the ledger


@dataclass(frozen=True)
class MoveView:
    move: StockMove
    lot_code: str
    item: items.Item
    unit_name: str
    location_code: str
    document_code: str | None
    # After it, of the item, lot or location that was asked for
    balance: Decimal | None


@dataclass(frozen=True)
class MoveFilter:
    item_id: uuid.UUID | None = None
    lot_id: uuid.UUID | None = None
    location_id: uuid.UUID | None = None
    reason: str | None = None
    since: date | None = None
    until: date | None = None


async def list_moves(
    database: Database, query: ListQuery, wanted: MoveFilter
) -> tuple[list[MoveView], int, bool]:
    about = [
        column == value
        for column, value in (
            (StockMove.item_id, wanted.item_id),
            (StockMove.lot_id, wanted.lot_id),
            (StockMove.location_id, wanted.location_id),
        )
        if value is not None
    ]
    order = (StockMove.moved_at, StockMove.id)
    # over all of its moves, before some of them are filtered out
    sums = (
        select(StockMove.id, func.sum(StockMove.quantity).over(order_by=order).label("balance"))
        .where(*about)
        .subquery()
    )
    # Pieces, litres and metres have no sum.
    one_unit = wanted.item_id is not None or wanted.lot_id is not None
    item, unit = items.Item, items.Unit
    move = StockMove
    columns = select(
        move,
        Lot.code,
        item,
        unit.name,
        Location.code,
        WriteOff.code,
        *((sums.c.balance,) if one_unit else ()),
    )
    statement = (
        columns.join(Lot, (Lot.tenant_id == move.tenant_id) & (Lot.id == move.lot_id))
        .join(item, (item.tenant_id == move.tenant_id) & (item.id == move.item_id))
        .join(unit, (unit.tenant_id == item.tenant_id) & (unit.id == item.unit_id))
        .join(
            Location,
            (Location.tenant_id == move.tenant_id) & (Location.id == move.location_id),
        )
        .outerjoin(
            WriteOff,
            (move.document_kind == "write_off")
            & (WriteOff.tenant_id == move.tenant_id)
            & (WriteOff.id == move.document_id),
        )
        .where(*about)
    )
    if one_unit:
        statement = statement.join(sums, sums.c.id == move.id)
    if wanted.reason is not None:
        statement = statement.where(move.reason == wanted.reason)
    if wanted.since is not None:
        statement = statement.where(move.moved_at >= _start_of(wanted.since))
    if wanted.until is not None:
        statement = statement.where(move.moved_at < _end_of(wanted.until))
    async with database.begin() as db:
        rows, total, more = await read_page(
            db,
            statement,
            query,
            sortable={"at": move.moved_at},
            default_sort="-at",
            searched=[Lot.code, item.code, item.name, WriteOff.code],
            row_id=move.id,
        )
        documents = {
            (row[0].document_kind, row[0].document_id) for row in rows if row[0].document_kind
        }
        names = await document_names(db, documents)
    views: list[MoveView] = []
    for move, lot_code, item, unit_name, location_code, document_code, *balance in rows:
        after = balance[0] if balance else None
        document_code = document_code or names.get(move.document_id)
        views.append(MoveView(move, lot_code, item, unit_name, location_code, document_code, after))
    return views, total, more


@dataclass(frozen=True)
class MovementRow:
    reason: str
    value_in: Decimal
    value_out: Decimal


@dataclass(frozen=True)
class Movement:
    """Value at the start + in − out = value at the end (BR-RPT-006)."""

    start: Decimal
    end: Decimal
    rows: Sequence[MovementRow]


async def movement(database: Database, since: date, until: date) -> Movement:
    if since > until:
        raise wrong("until")
    begin, end = _start_of(since), _end_of(until)
    amount = StockMove.value
    before = select(func.coalesce(func.sum(amount), 0)).where(StockMove.moved_at < begin)
    during = (
        select(
            StockMove.reason,
            func.coalesce(func.sum(amount).filter(amount > 0), 0),
            func.coalesce(-func.sum(amount).filter(amount < 0), 0),
        )
        .where(
            StockMove.moved_at >= begin,
            StockMove.moved_at < end,
            StockMove.reason != "relocation",  # out of one place and into another
        )
        .group_by(StockMove.reason)
        .order_by(StockMove.reason)
    )
    async with database.begin() as db:
        start = (await db.execute(before)).scalar_one()
        rows = [MovementRow(*row) for row in (await db.execute(during)).all()]
    change = sum((row.value_in - row.value_out for row in rows), Decimal(0))
    return Movement(start, start + change, rows)
