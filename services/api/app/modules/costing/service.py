"""What a product costs in several quantities (FR-CST). Only reads and calculates."""

import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.domain import costing, exact
from app.modules.items import service as items
from app.modules.purchasing import service as purchasing
from app.modules.recipes import service as recipes
from app.modules.settings import service as settings

type Database = async_sessionmaker[AsyncSession]
Problem = Literal["no_terms", "no_rate", "no_bom"]


@dataclass(frozen=True)
class PartCost:
    item_id: uuid.UUID
    item_code: str
    item_name: str
    unit_name: str
    quantity: Decimal
    vendor_id: uuid.UUID | None = None
    vendor_name: str | None = None
    price: Decimal | None = None
    price_unit: str | None = None
    currency: str | None = None
    lead_time_days: int | None = None
    cost: Decimal | None = None
    problem: Problem | None = None


@dataclass(frozen=True)
class OperationCost:
    item_code: str
    item_name: str
    routing_id: uuid.UUID
    routing_code: str
    work_center_name: str
    description: str
    quantity: Decimal
    minutes: Decimal
    cost: Decimal


@dataclass(frozen=True)
class Estimate:
    quantity: Decimal
    part_costs: list[PartCost] = field(default_factory=list[PartCost])
    operation_costs: list[OperationCost] = field(default_factory=list[OperationCost])
    without_routing: list[str] = field(default_factory=list[str])

    @property
    def materials(self) -> Decimal:
        return costing.total([p.cost for p in self.part_costs if p.cost is not None])

    @property
    def operations(self) -> Decimal:
        return costing.total([o.cost for o in self.operation_costs])

    @property
    def total(self) -> Decimal:
        return costing.total([self.materials, self.operations])

    @property
    def per_piece(self) -> Decimal:
        return costing.per_piece(self.total, self.quantity)

    @property
    def complete(self) -> bool:
        return all(part.problem is None for part in self.part_costs)

    @property
    def lead_time_days(self) -> int | None:
        known = [p.lead_time_days for p in self.part_costs if p.lead_time_days is not None]
        return max(known, default=None)

    @property
    def lead_time_complete(self) -> bool:
        return all(part.lead_time_days is not None for part in self.part_costs)


async def estimate(
    database: Database, bom_id: uuid.UUID, quantities: Sequence[Decimal]
) -> list[Estimate]:
    async with database.begin() as db:
        return await _of_bom(db, bom_id, quantities, await settings.rates(db))


async def _of_bom(
    db: AsyncSession,
    bom_id: uuid.UUID,
    quantities: Sequence[Decimal],
    rates: Mapping[str, Decimal],
) -> list[Estimate]:
    made = await recipes.structure(db, bom_id)
    bought = made.items.keys() - made.recipes.keys()
    offers = await purchasing.terms_in_order(db, bought, rates)
    return [_estimate(made, offers, rates, quantity) for quantity in quantities]


@dataclass(frozen=True)
class UnitCost:
    """What one piece costs, in the currency of the company."""

    per_piece: Decimal | None  # nothing is known at all
    complete: bool
    without_routing: bool = False  # something is made for nothing, as nobody has said how
    lead_time_days: int | None = None  # the longest of what is bought
    lead_time_complete: bool = True
    bom_id: uuid.UUID | None = None
    bom_revision: int | None = None


async def unit_costs(
    db: AsyncSession,
    wanted: Collection[tuple[uuid.UUID, Decimal]],
    rates: Mapping[str, Decimal],
) -> dict[tuple[uuid.UUID, Decimal], UnitCost]:
    """By item and quantity: made with the first BOM, or bought. Deleted items are not there."""
    present = await items.present_items(db, {item_id for item_id, _ in wanted})
    first = await recipes.first_boms(db, [i for i, one in present.items() if one.source == "made"])
    offers = await purchasing.terms_in_order(
        db, [i for i, one in present.items() if one.source != "made"], rates
    )
    result: dict[tuple[uuid.UUID, Decimal], UnitCost] = {}
    for item_id, item in present.items():
        quantities = [quantity for one, quantity in wanted if one == item_id]
        if item_id in first:
            bom_id, revision = first[item_id]
            for one in await _of_bom(db, bom_id, quantities, rates):
                result[item_id, one.quantity] = UnitCost(
                    one.per_piece,
                    one.complete,
                    bool(one.without_routing),
                    one.lead_time_days,
                    one.lead_time_complete,
                    bom_id,
                    revision,
                )
            continue
        used = recipes.UsedItem(item_id, item.code, item.name, "", item.source == "made")
        for quantity in quantities:
            part = _bought(used, quantity, offers.get(item_id, ()), rates)
            per_piece = None if part.cost is None else costing.per_piece(part.cost, quantity)
            result[item_id, quantity] = UnitCost(
                per_piece,
                part.problem is None,
                lead_time_days=part.lead_time_days,
                lead_time_complete=part.lead_time_days is not None,
            )
    return result


async def usual_cost(db: AsyncSession, item_id: uuid.UUID, quantity: Decimal) -> Decimal | None:
    """What one piece costs when so many are bought or made; None while something in it is not
    known (BR-CST-002)."""
    found = await unit_costs(db, {(item_id, quantity)}, await settings.rates(db))
    one = found.get((item_id, quantity))
    return one.per_piece if one and one.complete else None


def _estimate(
    made: recipes.Structure,
    offers: Mapping[uuid.UUID, Sequence[purchasing.Offer]],
    rates: Mapping[str, Decimal],
    quantity: Decimal,
) -> Estimate:
    parts_of = {
        item_id: [costing.Part(p.item_id, p.quantity, p.conversion) for p in recipe.parts]
        for item_id, recipe in made.recipes.items()
    }
    result = Estimate(quantity)
    for item_id, amount in costing.needed(made.product_id, quantity, parts_of).items():
        item, recipe = made.items[item_id], made.recipes.get(item_id)
        if recipe is None:
            result.part_costs.append(_bought(item, amount, offers.get(item_id, ()), rates))
        elif recipe.routing is None:
            result.without_routing.append(f"{item.code} {item.name}")
        else:
            result.operation_costs.extend(_worked(item, amount, recipe.routing))
    result.part_costs.sort(key=lambda part: part.item_code)
    return result


def _worked(
    item: recipes.UsedItem, quantity: Decimal, routing: recipes.UsedRouting
) -> list[OperationCost]:
    found: list[OperationCost] = []
    for one in routing.operations:
        minutes, cost = costing.operation(one.work, quantity)
        found.append(
            OperationCost(
                item_code=item.code,
                item_name=item.name,
                routing_id=routing.id,
                routing_code=routing.code,
                work_center_name=one.work_center_name,
                description=one.description,
                quantity=exact.rounded(quantity, 4),
                minutes=minutes,
                cost=cost,
            )
        )
    return found


def _bought(
    item: recipes.UsedItem,
    quantity: Decimal,
    offers: Sequence[purchasing.Offer],
    rates: Mapping[str, Decimal],
) -> PartCost:
    shown = exact.rounded(quantity, 4)
    known = (item.id, item.code, item.name, item.unit_name, shown)
    if item.is_made:
        return PartCost(*known, problem="no_bom")
    if not offers:
        return PartCost(*known, problem="no_terms")
    offer = costing.term_for(offers, quantity)
    rate = rates.get(offer.currency)
    cost = costing.bought(quantity, offer.price, rate, offer.conversion) if rate else None
    return PartCost(
        *known,
        vendor_id=offer.vendor_id,
        vendor_name=offer.vendor_name,
        price=offer.price,
        price_unit=offer.vendor_unit or item.unit_name,
        currency=offer.currency,
        lead_time_days=offer.lead_time_days,
        cost=cost,
        problem="no_rate" if cost is None else None,
    )
