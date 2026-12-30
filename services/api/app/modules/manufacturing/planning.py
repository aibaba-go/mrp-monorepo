"""What an order needs, before it is saved (FR-MFG-01, 03, BR-MFG-001, 002). Changes nothing."""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import AppError, uses_deleted, wrong
from app.domain import costing, exact
from app.domain.recipes import part_quantity
from app.modules.inventory import service as inventory
from app.modules.items import service as items
from app.modules.items.service import Item
from app.modules.recipes import service as recipes

type Database = async_sessionmaker[AsyncSession]
MOST_LEVELS = 9
_NOTHING = Decimal(0)
_LEAST = Decimal("0.0001")


@dataclass(frozen=True)
class PlannedPart:
    item: Item
    unit_name: str
    per_piece: Decimal
    conversion: Decimal
    quantity: Decimal
    free: Decimal  # of these
    unit_cost: Decimal  # 0: nobody knows
    made: "Plan | None" = None  # the order for what is missing

    @property
    def missing(self) -> Decimal:
        return self.quantity - self.free if self.item.is_stocked else _NOTHING


@dataclass(frozen=True)
class Plan:
    item: Item
    quantity: Decimal
    bom_id: uuid.UUID | None
    bom_revision: int | None
    parts: list[PlannedPart] = field(default_factory=list[PlannedPart])
    operations: list[recipes.UsedOperation] = field(default_factory=list[recipes.UsedOperation])

    @property
    def minutes(self) -> Decimal:
        return costing.total([costing.operation(o.work, self.quantity)[0] for o in self.operations])

    @property
    def operation_costs(self) -> Decimal:
        return costing.total([costing.operation(o.work, self.quantity)[1] for o in self.operations])

    @property
    def materials(self) -> Decimal:
        return costing.total([exact.multiply(p.quantity, p.unit_cost) for p in self.parts])

    @property
    def cost(self) -> Decimal:
        return exact.rounded(costing.total([self.materials, self.operation_costs]), 2)

    @property
    def per_piece(self) -> Decimal:
        return exact.rounded(exact.divide(self.cost, self.quantity), 6)

    @property
    def is_complete(self) -> bool:
        """Whether the costs of all parts are known."""
        return all(part.unit_cost for part in self.parts)

    def all_(self) -> Iterator["Plan"]:
        yield self
        for part in self.parts:
            if part.made:
                yield from part.made.all_()

    @property
    def item_ids(self) -> set[uuid.UUID]:
        return {i.id for one in self.all_() for i in [one.item, *(p.item for p in one.parts)]}


def _check_product(item: Item | None) -> Item:
    if item is None:
        raise wrong("item_id")
    if item.deleted_at is not None:
        raise uses_deleted([f"{item.code} {item.name}"])
    if item.source != "made":
        raise wrong("item_id", "item_is_bought")
    if not item.is_stocked:
        raise wrong("item_id", "item_not_stocked")
    if item.state == "draft":
        raise wrong("item_id", "item_is_draft")
    return item


async def make_plan(
    db: AsyncSession,
    item_id: uuid.UUID,
    quantity: Decimal,
    bom_id: uuid.UUID | None,
    *,
    with_parts: bool,
) -> Plan:
    """With the given BOM of the product, or its first one (BR-MFG-006). `with_parts`: also what
    is missing and can be made."""
    item = _check_product((await items.present_items(db, {item_id})).get(item_id))
    return await _plan(db, item, quantity, bom_id, {}, MOST_LEVELS if with_parts else 1)


async def _plan(
    db: AsyncSession,
    item: Item,
    quantity: Decimal,
    bom_id: uuid.UUID | None,
    taken: dict[uuid.UUID, Decimal],
    levels: int,
) -> Plan:
    """`taken`: of what is free, by the orders above."""
    revision: int | None = None
    if bom_id is None:
        first = (await recipes.first_boms(db, {item.id})).get(item.id)
        if first is None:
            return Plan(item, quantity, None, None)  # people add the parts
        bom_id, revision = first
    else:
        known = (await recipes.boms_in_use(db, {bom_id})).get(bom_id)
        if known is None:
            raise wrong("bom_id")
        revision = known.revision
    made = await recipes.structure(db, bom_id)
    if made.product_id != item.id:
        raise wrong("bom_id")
    recipe = made.recipes[item.id]
    used = await items.present_items(db, {part.item_id for part in recipe.parts})
    if len(used) < len({part.item_id for part in recipe.parts}):
        names = [f"{o.code} {o.name}" for i, o in made.items.items() if i not in used]
        raise uses_deleted(names)
    free = await inventory.bookings.free(db, [i.id for i in used.values() if i.is_stocked])
    with_bom = await recipes.first_boms(db, [i.id for i in used.values() if i.source == "made"])
    parts: list[PlannedPart] = []
    for one in recipe.parts:
        part, needed = used[one.item_id], part_quantity(one.quantity, quantity, one.conversion)
        needed = needed or _LEAST  # or it would be forgotten when more are made
        left = max(free.get(part.id, _NOTHING) - taken.get(part.id, _NOTHING), _NOTHING)
        there = min(left, needed)
        taken[part.id] = taken.get(part.id, _NOTHING) + there
        sub: Plan | None = None
        can_make = part.id in with_bom and part.is_stocked and part.state != "draft"
        if levels > 1 and can_make and needed > there:
            sub = await _plan(db, part, needed - there, None, taken, levels - 1)
        cost = await inventory.usual_cost(db, part.id, needed)
        parts.append(
            PlannedPart(
                part,
                made.items[part.id].unit_name,
                one.quantity,
                one.conversion,
                needed,
                there,
                cost,
                sub,
            )
        )
    operations = recipe.routing.operations if recipe.routing else []
    return Plan(item, quantity, bom_id, revision, parts, operations)


async def plan(
    database: Database,
    item_id: uuid.UUID,
    quantity: Decimal,
    bom_id: uuid.UUID | None,
    *,
    with_parts: bool,
) -> Plan:
    async with database.begin() as db:
        found = await make_plan(db, item_id, quantity, bom_id, with_parts=with_parts)
        if len(list(found.all_())) > 50:
            raise AppError(409, "too_many", "error.too_many", details={"most": 50})
        return found
