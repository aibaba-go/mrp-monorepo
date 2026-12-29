"""Routings: the operations that make a product, in order (FR-MFD-06)."""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access import Access
from app.core.errors import AppError, in_use, uses_deleted, wrong
from app.core.fields import plain
from app.core.lists import ListQuery
from app.core.numbers import take_number
from app.core.once import Submission, earlier_result, remember
from app.core.versions import check_version
from app.modules.items import service as items
from app.modules.items.service import Item
from app.modules.recipes import common, repository
from app.modules.recipes.common import Database
from app.modules.recipes.models import Bom, Operation, Routing, WorkCenter

COSTS = ("fixed_cost", "variable_cost")
_FIELDS = ("description", "setup_minutes", "cycle_minutes", "capacity", *COSTS)
# What a "wait" has: only the time of one cycle.
_NEUTRAL = {"setup_minutes": Decimal(0), "capacity": Decimal(1)} | dict.fromkeys(COSTS, Decimal(0))


@dataclass(frozen=True)
class RoutingView:
    routing: Routing
    item: Item
    operations: Sequence[tuple[Operation, WorkCenter]]


async def list_page(
    database: Database,
    query: ListQuery,
    *,
    item_id: uuid.UUID | None = None,
    deleted: bool = False,
) -> tuple[Sequence[tuple[Routing, Item, int]], int, bool]:
    conditions: list[ColumnElement[bool]] = [
        Routing.deleted_at.is_not(None) if deleted else Routing.deleted_at.is_(None)
    ]
    if item_id is not None:
        conditions.append(Routing.item_id == item_id)
    async with database.begin() as db:
        return await repository.list_recipes(db, Routing, conditions, query)


async def get(database: Database, routing_id: uuid.UUID) -> RoutingView:
    async with database.begin() as db:
        return await _view(db, *await common.find(db, Routing, routing_id))


async def _view(db: AsyncSession, routing: Routing, item: Item) -> RoutingView:
    rows = await repository.operations_of(db, routing.id)
    return RoutingView(routing, item, [(row[0], row[1]) for row in rows])


def _content(view: RoutingView) -> dict[str, Any]:
    return {
        "operations": [
            {
                "work_center_id": str(center.id),
                "work_center_code": center.code,
                "work_center_name": center.name,
                "kind": center.kind,
                **{
                    name: plain(value) if isinstance(value, Decimal) else value
                    for name in _FIELDS
                    if (value := getattr(operation, name)) is not None
                },
            }
            for operation, center in view.operations
        ]
    }


def _check_costs(actor: Access) -> None:
    if "costs:update" not in actor.permissions:
        raise AppError(403, "forbidden", "error.forbidden")


async def _settled(
    db: AsyncSession,
    actor: Access,
    operations: Sequence[Mapping[str, Any]],
    present: Mapping[uuid.UUID, Operation],
) -> list[dict[str, Any]]:
    """As they are stored. Costs that were not sent stay as they are: somebody who may not see
    them does not send them (AC-MFD-28)."""
    centers = await repository.work_centers_by_id(db, {o["work_center_id"] for o in operations})
    settled: list[dict[str, Any]] = []
    for sent in operations:
        center = centers.get(sent["work_center_id"])
        if center is None:
            raise wrong("operations")
        stored = present.get(sent["id"]) if sent.get("id") else None
        if sent.get("id") and stored is None and any(name not in sent for name in COSTS):
            # replaced by somebody meanwhile: its costs would be lost without a word
            raise AppError(409, "conflict", "error.conflict", ["operations"])
        operation = {name: sent[name] for name in _FIELDS if name in sent}
        for name in COSTS:
            before = getattr(stored, name) if stored else Decimal(0)
            if operation.setdefault(name, before) != before:
                _check_costs(actor)
        if center.kind == "wait":
            if any(name in sent and sent[name] != value for name, value in _NEUTRAL.items()):
                raise wrong("operations", "not_applicable")
            if stored and any(getattr(stored, name) for name in COSTS):
                _check_costs(actor)
            operation |= _NEUTRAL
        operation |= {"work_center_id": center.id, "kind": center.kind}
        if stored is not None:
            operation["id"] = stored.id
        settled.append(operation)
    if len({o["id"] for o in settled if "id" in o}) < sum("id" in o for o in settled):
        raise wrong("operations")
    return settled


async def create(
    database: Database, actor: Access, sent: Submission, values: dict[str, Any]
) -> RoutingView:
    operations = values.pop("operations")

    async def taken(db: AsyncSession, code: str) -> bool:
        return await repository.has_code(db, Routing, code)

    values["code"] = values["code"] or await take_number(database, "routing", taken)
    try:
        async with database.begin() as db:
            if (earlier := await earlier_result(db, sent)) is not None:
                return await _view(db, *await common.find(db, Routing, earlier))
            item = await common.product(db, values["item_id"])
            settled = await _settled(db, actor, operations, {})
            routing = Routing(**values, revision=1)
            db.add(routing)
            await db.flush()
            await remember(db, sent, routing.id)
            await repository.replace_operations(db, routing.id, settled)
            view = await _view(db, routing, item)
            await common.keep_version(db, routing, _content(view))
            await common.record_created(db, routing, item)
            return view
    except IntegrityError as error:
        raise common.refusal(error) from None


async def update(
    database: Database, actor: Access, routing_id: uuid.UUID, version: int, values: dict[str, Any]
) -> RoutingView:
    """`values` has only what changes; `operations` are all of them."""
    operations = values.pop("operations", None)
    try:
        async with database.begin() as db:
            routing, item = await common.changeable(db, Routing, routing_id, version)
            before = common.head_of(routing)
            for name, value in values.items():
                setattr(routing, name, value)
            view = await _view(db, routing, item)
            if operations is not None:
                present = {operation.id: operation for operation, _ in view.operations}
                settled = await _settled(db, actor, operations, present)
                stored = [
                    {n: getattr(o, n) for n in ("id", "work_center_id", "kind", *_FIELDS)}
                    for o in present.values()
                ]
                if settled != stored:
                    await repository.replace_operations(db, routing_id, settled)
                    routing.revision += 1
                    await db.flush()
                    view = await _view(db, routing, item)
                    await common.keep_version(db, routing, _content(view))
            await db.flush()
            await common.record_changed(db, routing, item, before)
            return view
    except IntegrityError as error:
        raise common.refusal(error) from None


async def delete(database: Database, routing_id: uuid.UUID, version: int) -> None:
    async with database.begin() as db:
        routing, item = await common.changeable(db, Routing, routing_id, version)
        using = repository.uses_routing(routing_id)
        if users := await repository.recipes_where(db, Bom, using, limit=11):
            raise in_use([common.label(*row) for row in users])
        await common.delete(db, routing, item)


async def restore(database: Database, routing_id: uuid.UUID, version: int) -> RoutingView:
    async with database.begin() as db:
        routing, item = await common.find(db, Routing, routing_id, lock=True)
        await check_version(db, "routing", routing, version)
        if routing.deleted_at is not None:
            await items.hold_items(db, [item.id])
            if item.deleted_at is not None:
                raise uses_deleted([f"{item.code} {item.name}"])
            await common.restore(db, routing, item)
        return await _view(db, routing, item)
