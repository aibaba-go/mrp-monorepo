"""Inquiries: what a customer asks for, and how far the answer is (FR-INQ).

Locks are taken in one order: customer, items, inquiry.
"""

import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import ColumnElement, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.access import not_found
from app.core.action_log import changed, record
from app.core.clock import local_today
from app.core.db import broken_constraint
from app.core.errors import AppError, in_use, uses_deleted, wrong
from app.core.fields import plain
from app.core.lists import ListQuery
from app.core.numbers import take_number
from app.core.once import Submission, earlier_result, remember
from app.core.versions import check_version
from app.modules.crm import repository
from app.modules.crm.managers import check_manager
from app.modules.crm.models import Customer, Inquiry, InquiryLine, Quotation
from app.modules.identity import service as identity
from app.modules.items import service as items
from app.modules.items.service import Item

type Database = async_sessionmaker[AsyncSession]

_FIELDS = (
    "code",
    "title",
    "status",
    "lost_reason",
    "contact_name",
    "customer_reference",
    "received_on",
    "wanted_on",
    "manager_id",
    "notes",
)
_LINE_FIELDS = ("item_id", "unit_id", "requirement", "quantities")


@dataclass(frozen=True)
class LineView:
    line: InquiryLine
    item: Item | None
    unit_name: str


@dataclass(frozen=True)
class InquiryView:
    inquiry: Inquiry
    customer: Customer
    manager_name: str | None
    lines: Sequence[LineView] = field(default=())


@dataclass(frozen=True)
class InquiryFilter:
    status: str | None = None
    manager_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    deleted: bool = False


def _label(inquiry: Inquiry) -> str:
    return f"{inquiry.code} {inquiry.title}"


async def _users(db: AsyncSession, condition: ColumnElement[bool]) -> list[str]:
    return [
        _label(inquiry) for inquiry in await repository.inquiries_where(db, condition, limit=11)
    ]


async def users_of_item(db: AsyncSession, item_id: uuid.UUID) -> list[str]:
    """The inquiries that keep an item from being deleted (FR-INQ-06)."""
    return await _users(db, repository.asks_for(item_id))


async def users_of_unit(db: AsyncSession, unit_id: uuid.UUID) -> tuple[list[str], list[str]]:
    """(present, deleted) ones: a deleted inquiry keeps its unit as well."""
    uses = repository.counts_in(unit_id)
    deleted = await repository.inquiries_where(db, uses, limit=11, deleted=True)
    return await _users(db, uses), [_label(inquiry) for inquiry in deleted]


async def users_of_customer(db: AsyncSession, customer_id: uuid.UUID) -> list[str]:
    return await _users(db, Inquiry.customer_id == customer_id)


async def list_page(
    database: Database, query: ListQuery, wanted: InquiryFilter
) -> tuple[list[InquiryView], int, bool]:
    conditions: list[ColumnElement[bool]] = [
        Inquiry.deleted_at.is_not(None) if wanted.deleted else Inquiry.deleted_at.is_(None)
    ]
    if wanted.status is not None:
        conditions.append(Inquiry.status == wanted.status)
    if wanted.manager_id is not None:
        conditions.append(Inquiry.manager_id == wanted.manager_id)
    if wanted.customer_id is not None:
        conditions.append(Inquiry.customer_id == wanted.customer_id)
    async with database.begin() as db:
        rows, total, more = await repository.list_inquiries(db, conditions, query)
        names = {member.id: member.name for member in await identity.member_names(db)}
    views = [
        InquiryView(inquiry, customer, names.get(inquiry.manager_id or inquiry.id))
        for inquiry, customer in rows
    ]
    return views, total, more


async def get(database: Database, inquiry_id: uuid.UUID) -> InquiryView:
    async with database.begin() as db:
        return await _view(db, inquiry_id)


async def _view(db: AsyncSession, inquiry_id: uuid.UUID, *, lock: bool = False) -> InquiryView:
    row = await repository.inquiry_by_id(db, inquiry_id, lock=lock)
    if row is None:
        raise not_found()
    inquiry, customer = row
    manager = await identity.member_name(db, inquiry.manager_id) if inquiry.manager_id else None
    lines = [LineView(*line) for line in await repository.lines_of(db, inquiry_id)]
    return InquiryView(inquiry, customer, manager.name if manager else None, lines)


def _in_words(view: InquiryView) -> dict[str, Any]:
    """An inquiry as the action log shows it."""
    state = {name: getattr(view.inquiry, name) for name in _FIELDS if name != "manager_id"}
    for name in ("received_on", "wanted_on"):
        state[name] = state[name].isoformat() if state[name] else None

    def words(line: LineView) -> str:
        item = f" ({line.item.code})" if line.item else ""
        quantities = " / ".join(plain(quantity) for quantity in line.line.quantities)
        return f"{line.line.requirement}{item}: {quantities} {line.unit_name}"

    return state | {
        "customer": f"{view.customer.code} {view.customer.name}",
        "manager": view.manager_name,
        "lines": "; ".join(words(line) for line in view.lines),
    }


def _settled(inquiry: Mapping[str, Any], sent: Mapping[str, Any]) -> dict[str, Any]:
    """Checked, and without a reason where nothing was lost."""
    settled = dict(inquiry)
    if "received_on" in sent and settled["received_on"] > local_today():
        raise wrong("received_on", "in_future")
    if settled["status"] != "lost":
        settled["lost_reason"] = None
    elif not settled["lost_reason"]:
        raise wrong("lost_reason", "reason_required")
    return settled


async def _settled_lines(
    db: AsyncSession, lines: Sequence[Mapping[str, Any]], present: Collection[InquiryLine] = ()
) -> list[dict[str, Any]]:
    """As they are stored; nobody deletes the items until the end."""
    ids = [line["id"] for line in lines if line["id"] is not None]
    if len(set(ids)) < len(ids):
        raise wrong("lines")
    own = {line.id for line in present}
    wanted = {line["item_id"] for line in lines if line["item_id"] is not None}
    held = await items.hold_items(db, wanted) if wanted else {}
    if len(held) < len(wanted):
        raise wrong("lines")
    if gone := [f"{i.code} {i.name}" for i in held.values() if i.deleted_at is not None]:
        raise uses_deleted(gone)
    settled: list[dict[str, Any]] = []
    for line in lines:
        quantities = sorted(line["quantities"])
        if len(set(quantities)) < len(quantities):
            raise wrong("lines", "quantity_twice")
        item = held.get(line["item_id"])
        unit_id = item.unit_id if item else line["unit_id"]
        if unit_id is None:
            raise wrong("lines", "unknown_unit")
        # somebody may keep a line that somebody else has removed meanwhile
        line_id = line["id"] if line["id"] in own else None
        settled.append({**line, "id": line_id, "quantities": quantities, "unit_id": unit_id})
    return settled


def _contents(lines: Sequence[Mapping[str, Any]]) -> list[list[Any]]:
    return [[line[name] for name in _LINE_FIELDS] for line in lines]


async def hold_customer(db: AsyncSession, customer_id: uuid.UUID) -> Customer:
    """Nobody deletes it until the end of the transaction."""
    customer = await repository.customer_by_id(db, customer_id, lock=True)
    if customer is None:
        raise wrong("customer_id")
    return customer


async def create(database: Database, sent: Submission, values: dict[str, Any]) -> InquiryView:
    lines = values.pop("lines")
    values["received_on"] = values["received_on"] or local_today()
    settled = _settled(values, values)
    settled["code"] = settled["code"] or await take_number(
        database, "inquiry", repository.inquiry_has_code
    )
    inquiry = Inquiry(**settled)
    try:
        async with database.begin() as db:
            if (earlier := await earlier_result(db, sent)) is not None:
                return await _view(db, earlier)
            if (await hold_customer(db, inquiry.customer_id)).deleted_at is not None:
                raise wrong("customer_id")
            await check_manager(db, inquiry.manager_id)
            stored = await _settled_lines(db, lines)
            db.add(inquiry)
            await db.flush()
            await remember(db, sent, inquiry.id)
            await repository.save_lines(db, inquiry.id, stored)
            view = await _view(db, inquiry.id)
            content = {k: (None, v) for k, v in _in_words(view).items() if v is not None}
            await record(db, "create", "inquiry", inquiry.id, _label(inquiry), content)
            return view
    except IntegrityError as error:
        raise _refusal(error) from None


async def _changeable(db: AsyncSession, inquiry_id: uuid.UUID, version: int) -> InquiryView:
    view = await _view(db, inquiry_id, lock=True)
    if view.inquiry.deleted_at is not None:
        raise AppError(409, "record_deleted", "error.record_deleted")
    await check_version(db, "inquiry", view.inquiry, version)
    return view


async def update(
    database: Database, inquiry_id: uuid.UUID, version: int, values: dict[str, Any]
) -> InquiryView:
    """`values` has only what changes; `lines` are all of them."""
    lines = values.pop("lines", None)
    try:
        async with database.begin() as db:
            if lines is not None:  # before the inquiry, as everywhere
                await items.hold_items(db, {one["item_id"] for one in lines} - {None})
            view = await _changeable(db, inquiry_id, version)
            inquiry, before = view.inquiry, _in_words(view)
            if "manager_id" in values:
                await check_manager(db, values["manager_id"], inquiry.manager_id)
            present = {name: getattr(inquiry, name) for name in _FIELDS}
            for name, value in _settled(present | values, values).items():
                setattr(inquiry, name, value)
            if lines is not None:
                own = [one.line for one in view.lines]
                stored = await _settled_lines(db, lines, own)
                # the same content is no change, whichever IDs came with it
                if _contents(stored) != _contents([vars(one) for one in own]):
                    await repository.save_lines(db, inquiry_id, stored, own)
                    repository.touch(inquiry)  # they belong to it
            await db.flush()
            view = await _view(db, inquiry_id)
            if differences := changed(before, _in_words(view)):
                await record(db, "update", "inquiry", inquiry_id, _label(inquiry), differences)
            return view
    except IntegrityError as error:
        raise _refusal(error) from None


async def delete(database: Database, inquiry_id: uuid.UUID, version: int) -> None:
    async with database.begin() as db:
        inquiry = (await _changeable(db, inquiry_id, version)).inquiry
        used = Quotation.inquiry_id == inquiry_id
        if users := await repository.quotations_where(db, used, limit=11):
            raise in_use([f"{one.code} {one.title}" for one in users])
        inquiry.deleted_at = func.now()
        await record(db, "delete", "inquiry", inquiry_id, _label(inquiry))


async def restore(database: Database, inquiry_id: uuid.UUID, version: int) -> InquiryView:
    async with database.begin() as db:
        view = await _view(db, inquiry_id)
        customer = await hold_customer(db, view.customer.id)
        used = {one.item.id for one in view.lines if one.item}
        held = await items.hold_items(db, used) if used else {}
        view = await _view(db, inquiry_id, lock=True)
        inquiry = view.inquiry
        await check_version(db, "inquiry", inquiry, version)
        if inquiry.deleted_at is None:
            return view
        if gone := [
            f"{one.code} {one.name}" for one in [customer, *held.values()] if one.deleted_at
        ]:
            raise uses_deleted(gone)
        inquiry.deleted_at = None
        await record(db, "restore", "inquiry", inquiry_id, _label(inquiry))
        return view


def _refusal(error: IntegrityError) -> Exception:
    match broken_constraint(error):
        case "uq_inquiry_tenant_id_code":
            return AppError(409, "number_taken", "error.number_taken", ["code"])
        case "fk_inquiry_tenant_id_manager_id":  # removed in this moment
            return wrong("manager_id")
        case "fk_inquiry_line_tenant_id_unit_id":
            return wrong("lines", "unknown_unit")
        case _:
            return error


# ---- for quotations, in their transaction


async def view(db: AsyncSession, inquiry_id: uuid.UUID) -> InquiryView:
    return await _view(db, inquiry_id)


async def hold(db: AsyncSession, inquiry_id: uuid.UUID) -> Inquiry:
    """Also a deleted one; nobody changes it until the end of the transaction."""
    return (await _view(db, inquiry_id, lock=True)).inquiry


async def follow(
    db: AsyncSession, inquiry_id: uuid.UUID, statuses: Collection[str], status: str
) -> None:
    """The status of its quotation decides, if it has one of `statuses` (FR-INQ-14)."""
    inquiry = await hold(db, inquiry_id)
    if inquiry.status not in statuses:
        return
    changes = {"status": (inquiry.status, status)}
    if inquiry.lost_reason is not None:
        changes["lost_reason"] = (inquiry.lost_reason, "")
    inquiry.status, inquiry.lost_reason = status, None
    await record(db, "update", "inquiry", inquiry_id, _label(inquiry), changes)
