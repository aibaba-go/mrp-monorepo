"""What other modules may use of this one. The endpoints use `work_centers`, `routings` and
`boms` next to this file."""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.domain.costing import Work
from app.modules.recipes import boms, common, repository
from app.modules.recipes.models import Bom, Operation, Routing, WorkCenter


async def users_of_item(db: AsyncSession, item_id: uuid.UUID) -> list[str]:
    """The BOMs and routings that keep an item from being deleted (FR-ITM-06)."""
    uses = repository.uses_part(item_id) | (Bom.item_id == item_id)
    boms = await repository.recipes_where(db, Bom, uses, limit=11)
    routings = await repository.recipes_where(db, Routing, Routing.item_id == item_id, limit=11)
    return [common.label(recipe, item) for recipe, item in [*boms, *routings]]


# ---- how something is made, over all levels, for estimates


@dataclass(frozen=True)
class UsedItem:
    id: uuid.UUID
    code: str
    name: str
    unit_name: str
    is_made: bool


@dataclass(frozen=True)
class UsedPart:
    item_id: uuid.UUID
    quantity: Decimal  # for one piece, in the unit of the line
    conversion: Decimal  # so many of that unit are one stock unit


@dataclass(frozen=True)
class UsedOperation:
    work_center_id: uuid.UUID
    work_center_name: str
    description: str
    work: Work


@dataclass(frozen=True)
class UsedRouting:
    id: uuid.UUID
    code: str
    operations: list[UsedOperation]


@dataclass(frozen=True)
class Recipe:
    parts: list[UsedPart]
    routing: UsedRouting | None


@dataclass(frozen=True)
class Structure:
    product_id: uuid.UUID
    items: dict[uuid.UUID, UsedItem]
    recipes: dict[uuid.UUID, Recipe]  # of the items that are made here


async def structure(db: AsyncSession, bom_id: uuid.UUID) -> Structure:
    """The BOM, and below it the first BOM of every made part; each with its first routing."""
    bom, product = await common.find(db, Bom, bom_id)
    if bom.deleted_at is not None:  # others may contain its product now, which would be a loop
        raise AppError(409, "record_deleted", "error.record_deleted")
    lines, made_with = await boms.below(db, bom_id)
    used = {product.id: UsedItem(product.id, product.code, product.name, "", True)}
    for view in (view for views in lines.values() for view in views):
        item = view.item
        used[item.id] = UsedItem(
            item.id, item.code, item.name, view.unit_name, item.source == "made"
        )
    by_item: dict[uuid.UUID, Bom] = {**made_with, product.id: bom}
    routings = await repository.first_routings(db, [one.id for one in by_item.values()])
    operations: dict[uuid.UUID, list[UsedOperation]] = {}
    for operation, center in await repository.operations_of(
        db, *{routing.id for routing in routings.values()}
    ):
        operations.setdefault(operation.routing_id, []).append(_used(operation, center))
    return Structure(
        product.id,
        used,
        {
            item_id: Recipe(
                [
                    UsedPart(
                        view.item.id,
                        view.line.quantity,
                        view.conversion.quantity if view.conversion else Decimal(1),
                    )
                    for view in lines.get(one.id, [])
                ],
                UsedRouting(routing.id, routing.code, operations.get(routing.id, []))
                if (routing := routings.get(one.id))
                else None,
            )
            for item_id, one in by_item.items()
        },
    )


def _used(operation: Operation, center: WorkCenter) -> UsedOperation:
    return UsedOperation(
        center.id,
        center.name,
        operation.description,
        Work(
            waits=operation.kind == "wait",
            setup_minutes=operation.setup_minutes,
            cycle_minutes=operation.cycle_minutes,
            capacity=operation.capacity,
            fixed_cost=operation.fixed_cost,
            variable_cost=operation.variable_cost,
            hourly_rate=center.hourly_rate,
        ),
    )


@dataclass(frozen=True)
class BomInUse:
    """A BOM that somebody has written down with a version of it."""

    code: str
    revision: int  # the present one
    deleted: bool


async def boms_in_use(db: AsyncSession, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, BomInUse]:
    """Also deleted ones."""
    return {
        bom.id: BomInUse(bom.code, bom.revision, bom.deleted_at is not None)
        for bom in await repository.boms_by_id(db, ids)
    }


async def first_boms(
    db: AsyncSession, item_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, tuple[uuid.UUID, int]]:
    """By product: (its first BOM, the present version of it)."""
    found = await repository.first_boms(db, item_ids)
    return {item_id: (bom.id, bom.revision) for item_id, bom in found.items()}
