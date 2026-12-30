"""What customers say after they have got their goods, what is done about it, and the end of an
order (FR-FBK).

Locks: the order of the customer, then its feedback. So an order is never closed while somebody
writes down what is wrong with it.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.access import not_found
from app.core.action_log import changed, record
from app.core.clock import local_today, utcnow
from app.core.db import broken_constraint
from app.core.errors import AppError, first_ten, wrong
from app.core.fields import plain
from app.core.lists import ListQuery
from app.core.numbers import take_number
from app.core.once import Submission, earlier_result, remember
from app.core.versions import check_version
from app.modules.crm import service as crm
from app.modules.crm.service import Customer, CustomerOrder
from app.modules.feedback import repository
from app.modules.feedback.models import Feedback
from app.modules.identity import service as identity
from app.modules.inventory import service as inventory
from app.modules.manufacturing import service as manufacturing
from app.modules.recipes import service as recipes
from app.modules.shipping import service as shipping

type Database = async_sessionmaker[AsyncSession]
KIND = "feedback"
_FIELDS = ("code", "kind", "text", "status", "solution", "result")
_ABOUT = ("shipment_id", "shipment_line_id", "quantity")


@dataclass(frozen=True)
class FeedbackView:
    feedback: Feedback
    order: CustomerOrder
    customer: Customer
    manager_name: str | None
    shipment_code: str | None
    goods: repository.Goods | None
    lot: inventory.LotShown | None
    replacement_code: str | None
    manufacturing_order_code: str | None
    bom_code: str | None


@dataclass(frozen=True)
class ListedFeedback:
    feedback: Feedback
    order: CustomerOrder
    customer: Customer
    manager_name: str | None


@dataclass(frozen=True)
class FeedbackFilter:
    status: str | None = None
    kind: str | None = None
    manager_id: uuid.UUID | None = None
    order_id: uuid.UUID | None = None
    replacement_id: uuid.UUID | None = None


def _wrong_status() -> AppError:
    return AppError(409, "wrong_status", "error.wrong_status")


def _label(feedback: Feedback, customer: Customer) -> str:
    return f"{feedback.code} {customer.name}"


async def about_shipment(db: AsyncSession, shipment_id: uuid.UUID) -> list[str]:
    """What keeps a shipment from being undone."""
    return await repository.codes(db, Feedback.shipment_id == shipment_id)


# ---- reading


async def list_page(
    database: Database, query: ListQuery, wanted: FeedbackFilter
) -> tuple[list[ListedFeedback], int, bool]:
    conditions: list[ColumnElement[bool]] = [
        column == value
        for column, value in (
            (Feedback.status, wanted.status),
            (Feedback.kind, wanted.kind),
            (Feedback.manager_id, wanted.manager_id),
            (Feedback.order_id, wanted.order_id),
            (Feedback.replacement_id, wanted.replacement_id),
        )
        if value is not None
    ]
    async with database.begin() as db:
        rows, total, more = await repository.list_feedback(db, conditions, query)
        names = {member.id: member.name for member in await identity.member_names(db)}
    listed = [
        ListedFeedback(one, order, customer, names.get(one.manager_id) if one.manager_id else None)
        for one, order, customer in rows
    ]
    return listed, total, more


async def get(database: Database, feedback_id: uuid.UUID) -> FeedbackView:
    async with database.begin() as db:
        return await _view(db, feedback_id)


async def _view(db: AsyncSession, feedback_id: uuid.UUID, *, lock: bool = False) -> FeedbackView:
    row = await repository.by_id(db, feedback_id, lock=lock)
    if row is None:
        raise not_found()
    one, order, customer = row
    manager = await identity.member_name(db, one.manager_id) if one.manager_id else None
    goods = await repository.goods(db, one.shipment_line_id) if one.shipment_line_id else None
    lot = None
    if goods and goods.line.lot_id:
        lot = (await inventory.lots_shown(db, {goods.line.lot_id})).get(goods.line.lot_id)
    shipments = await shipping.names_of(db, {one.shipment_id}) if one.shipment_id else {}
    orders = await crm.names_of_orders(db, {one.replacement_id}) if one.replacement_id else {}
    made_id, bom_id = one.manufacturing_order_id, one.bom_id
    made = await manufacturing.names_of(db, {made_id}) if made_id else {}
    boms = await recipes.boms_in_use(db, {bom_id}) if bom_id else {}
    return FeedbackView(
        feedback=one,
        order=order,
        customer=customer,
        manager_name=manager.name if manager else None,
        shipment_code=shipments.get(one.shipment_id) if one.shipment_id else None,
        goods=goods,
        lot=lot,
        replacement_code=orders.get(one.replacement_id) if one.replacement_id else None,
        manufacturing_order_code=made.get(made_id) if made_id else None,
        bom_code=boms[bom_id].code if bom_id else None,
    )


def _in_words(view: FeedbackView) -> dict[str, Any]:
    one = view.feedback
    goods = None
    if view.goods:
        lot = f" ({view.lot.code})" if view.lot else ""
        amount = f": {plain(one.quantity)} {view.goods.unit_name}" if one.quantity else ""
        goods = f"{view.goods.line.description}{lot}{amount}"
    return {name: getattr(one, name) for name in _FIELDS} | {
        "customer": f"{view.customer.code} {view.customer.name}",
        "order": view.order.code,
        "shipment": view.shipment_code,
        "goods": goods,
        "reported_on": one.reported_on.isoformat(),
        "manager": view.manager_name,
        "replacement": view.replacement_code,
        "manufacturing_order": view.manufacturing_order_code,
        "bom": view.bom_code,
    }


# ---- writing


def _refusal(error: IntegrityError) -> Exception:
    match broken_constraint(error):
        case "uq_feedback_tenant_id_code":
            return AppError(409, "number_taken", "error.number_taken", ["code"])
        case "fk_feedback_tenant_id_manager_id":
            return wrong("manager_id")
        case "fk_feedback_tenant_id_manufacturing_order_id":
            return wrong("manufacturing_order_id")
        case "fk_feedback_tenant_id_bom_id":
            return wrong("bom_id")
        case _:
            return error


async def _about(
    db: AsyncSession, order_id: uuid.UUID, values: Mapping[str, Any]
) -> dict[str, Any]:
    """Which goods it is about, checked: they have left for this order (FR-FBK-01)."""
    shipment_id, line_id = values.get("shipment_id"), values.get("shipment_line_id")
    quantity: Decimal | None = values.get("quantity")
    if line_id is not None:
        goods = await repository.goods(db, line_id)
        if goods is None or shipment_id not in (None, goods.shipment.id):
            raise wrong("shipment_line_id")
        if quantity is not None and quantity > goods.line.quantity:
            raise wrong("quantity")
        shipment = goods.shipment
    elif quantity is not None:
        raise wrong("shipment_line_id")
    elif shipment_id is None:
        return dict.fromkeys(_ABOUT)
    else:
        shipment = await repository.shipment(db, shipment_id)
    if shipment is None or shipment.order_id != order_id or shipment.status != "shipped":
        raise wrong("shipment_id")
    return {"shipment_id": shipment.id, "shipment_line_id": line_id, "quantity": quantity}


def _check_day(day: date) -> None:
    if day > local_today():
        raise wrong("reported_on", "in_future")


async def create(
    database: Database, sent: Submission, order_id: uuid.UUID, values: dict[str, Any]
) -> FeedbackView:
    """For an order of which something has left. If it was closed, it is open again."""
    values["reported_on"] = values.get("reported_on") or local_today()
    _check_day(values["reported_on"])
    code = await take_number(database, KIND, repository.has_code)
    try:
        async with database.begin() as db:
            if (earlier := await earlier_result(db, sent)) is not None:
                return await _view(db, earlier)
            order = await crm.to_ship(db, order_id, lock=True)
            if not any(one.line.shipped for one in order.lines):
                raise AppError(409, "not_shipped", "error.not_shipped", ["order_id"])
            await crm.check_responsible(db, values.get("manager_id"))
            values |= await _about(db, order_id, values)
            one = Feedback(code=code, order_id=order_id, status="open", **values)
            db.add(one)
            await db.flush()
            await remember(db, sent, one.id)
            await crm.open_order_again(db, order_id)
            view = await _view(db, one.id)
            content = {k: (None, v) for k, v in _in_words(view).items() if v is not None}
            await record(db, "create", KIND, one.id, _label(one, view.customer), content)
            return view
    except IntegrityError as error:
        raise _refusal(error) from None


async def _open(
    db: AsyncSession, feedback_id: uuid.UUID, version: int, *statuses: str
) -> FeedbackView:
    """Locked after its order, and in one of these states."""
    row = await repository.by_id(db, feedback_id)
    if row is None:
        raise not_found()
    await crm.to_ship(db, row[0].order_id, lock=True, also_deleted=True)
    view = await _view(db, feedback_id, lock=True)
    await check_version(db, KIND, view.feedback, version)
    if view.feedback.status not in statuses:
        raise _wrong_status()
    return view


async def _saved(db: AsyncSession, view: FeedbackView, before: Mapping[str, Any]) -> FeedbackView:
    await db.flush()
    after = await _view(db, view.feedback.id)
    if differences := changed(before, _in_words(after)):
        label = _label(after.feedback, after.customer)
        await record(db, "update", KIND, after.feedback.id, label, differences)
    return after


async def update(
    database: Database, feedback_id: uuid.UUID, version: int, values: dict[str, Any]
) -> FeedbackView:
    """`values` has only what changes."""
    if "reported_on" in values:
        _check_day(values["reported_on"])
    try:
        async with database.begin() as db:
            view = await _open(db, feedback_id, version, "open", "in_progress")
            one, before = view.feedback, _in_words(view)
            if "manager_id" in values:
                await crm.check_responsible(db, values["manager_id"], one.manager_id)
            if values.keys() & set(_ABOUT):
                present = {name: getattr(one, name) for name in _ABOUT}
                values |= await _about(db, one.order_id, present | values)
            other = values.get("replacement_id")
            if other is not None and other != one.replacement_id:
                await _check_replacement(db, view, other)
            for name, value in values.items():
                setattr(one, name, value)
            return await _saved(db, view, before)
    except IntegrityError as error:
        raise _refusal(error) from None


async def _check_replacement(db: AsyncSession, view: FeedbackView, order_id: uuid.UUID) -> None:
    if order_id not in await crm.names_of_orders(db, {order_id}) or order_id == view.order.id:
        raise wrong("replacement_id")
    if (await crm.to_ship(db, order_id)).customer.id != view.customer.id:
        raise wrong("replacement_id")


async def start(database: Database, feedback_id: uuid.UUID, version: int) -> FeedbackView:
    async with database.begin() as db:
        view = await _open(db, feedback_id, version, "open")
        before = _in_words(view)
        view.feedback.status = "in_progress"
        return await _saved(db, view, before)


async def finish(
    database: Database, feedback_id: uuid.UUID, version: int, solution: str, result: str
) -> FeedbackView:
    async with database.begin() as db:
        view = await _open(db, feedback_id, version, "open", "in_progress")
        one, before = view.feedback, _in_words(view)
        one.status, one.done_at = "done", utcnow()
        one.solution, one.result = solution, result
        return await _saved(db, view, before)


async def reopen(database: Database, feedback_id: uuid.UUID, version: int) -> FeedbackView:
    """Something is still to be done, so also for its order."""
    async with database.begin() as db:
        view = await _open(db, feedback_id, version, "done")
        before = _in_words(view)
        view.feedback.status, view.feedback.done_at = "in_progress", None
        await crm.open_order_again(db, view.order.id)
        return await _saved(db, view, before)


async def delete(database: Database, feedback_id: uuid.UUID, version: int) -> None:
    """For good; the log keeps what it said."""
    async with database.begin() as db:
        view = await _open(db, feedback_id, version, "open", "in_progress", "done")
        content = {k: (v, None) for k, v in _in_words(view).items() if v is not None}
        label = _label(view.feedback, view.customer)
        await db.delete(view.feedback)
        await record(db, "delete", KIND, feedback_id, label, content)


async def replace(database: Database, sent: Submission, feedback_id: uuid.UUID) -> FeedbackView:
    """A draft of an order with the goods that it is about, for nothing (AC-FBK-03)."""
    code = await crm.take_order_number(database)
    async with database.begin() as db:
        if (earlier := await earlier_result(db, sent)) is not None:
            return await _view(db, earlier)
        found = await _view(db, feedback_id)
        goods, quantity = found.goods, found.feedback.quantity
        if goods is None or quantity is None:
            raise wrong("quantity")
        # first, as that locks the customer and the item
        order = await crm.replacement(
            db,
            code,
            found.order.id,
            description=goods.line.description,
            item_id=goods.line.item_id,
            unit_id=goods.line.unit_id,
            quantity=quantity,
        )
        view = await _open(db, feedback_id, found.feedback.version, "open", "in_progress")
        if view.feedback.replacement_id is not None:
            details = {"name": view.replacement_code}
            raise AppError(409, "already_replaced", "error.already_replaced", None, details)
        before = _in_words(view)
        view.feedback.replacement_id = order.order.id
        view.feedback.status = "in_progress"
        await remember(db, sent, feedback_id)
        return await _saved(db, view, before)


# ---- the end of an order


async def close(database: Database, order_id: uuid.UUID, version: int) -> CustomerOrder:
    """BR-SAL-013"""
    async with database.begin() as db:
        order = (await crm.to_ship(db, order_id, lock=True)).order
        if order.status != "confirmed" or not order.is_shipped:
            raise AppError(409, "not_all_shipped", "error.not_all_shipped")
        shipments = await shipping.of_order(db, order_id)
        left = [one.code for one in shipments if one.delivered_on is None]
        still = (Feedback.order_id == order_id, Feedback.status != "done")
        if left := left + await repository.codes(db, *still):
            details = {"names": first_ten(left)}
            raise AppError(409, "cannot_close", "error.cannot_close", None, details)
        return await crm.close_order(db, order_id, version)


async def open_again(database: Database, order_id: uuid.UUID, version: int) -> CustomerOrder:
    async with database.begin() as db:
        return await crm.open_order_again(db, order_id, version)
