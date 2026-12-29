"""What it costs to make something, without a database (BR-CST-003, 007, BR-PUR-002)."""

from collections.abc import Hashable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_HALF_UP, Context, Decimal
from typing import Protocol

from app.domain.recipes import part_quantity

_EXACT = Context(prec=500, rounding=ROUND_HALF_UP)
_FOUR = Decimal("0.0001")


@dataclass(frozen=True)
class Part[K]:
    item: K
    per_piece: Decimal
    conversion: Decimal = Decimal(1)  # so many of the unit of the line are one stock unit


def needed[K: Hashable](
    product: K, pieces: Decimal, parts_of: Mapping[K, Sequence[Part[K]]]
) -> dict[K, Decimal]:
    """How much of every item, over all levels, the product itself first. An item that is used in
    several places counts once with the sum. `parts_of` has no loops (BR-MFG-005)."""
    waiting: dict[K, int] = {product: 0}  # item: in how many lines above that are not done yet
    todo = [product]
    while todo:
        for part in parts_of.get(todo.pop(), ()):
            if part.item not in waiting:
                waiting[part.item] = 0
                todo.append(part.item)
            waiting[part.item] += 1
    amounts = dict.fromkeys(waiting, Decimal(0))
    amounts[product] = pieces
    ready = [product]
    done: dict[K, Decimal] = {}
    while ready:
        item = ready.pop()
        done[item] = amounts[item]
        for part in parts_of.get(item, ()):
            amount = part_quantity(part.per_piece, amounts[item], part.conversion)
            amounts[part.item] = _EXACT.add(amounts[part.item], amount)
            waiting[part.item] -= 1
            if waiting[part.item] == 0:
                ready.append(part.item)
    return done


class Term(Protocol):
    @property
    def min_quantity(self) -> Decimal: ...
    @property
    def conversion(self) -> Decimal: ...


def term_for[T: Term](terms: Sequence[T], quantity: Decimal) -> T:
    """Of the terms of an item, the best first: the first whose minimum is reached, else the
    first (BR-PUR-002)."""
    for term in terms:
        if term.min_quantity * term.conversion <= quantity:
            return term
    return terms[0]


def bought(quantity: Decimal, price: Decimal, rate: Decimal, conversion: Decimal) -> Decimal:
    """What `quantity` stock units cost; the price is for `conversion` of them."""
    exact = _EXACT.divide(_EXACT.multiply(_EXACT.multiply(quantity, price), rate), conversion)
    return exact.quantize(_FOUR, context=_EXACT)


@dataclass(frozen=True)
class Work:
    waits: bool  # time without a machine: once, whatever the quantity, and it costs nothing
    setup_minutes: Decimal
    cycle_minutes: Decimal
    capacity: Decimal
    fixed_cost: Decimal
    variable_cost: Decimal
    hourly_rate: Decimal | None


def operation(work: Work, quantity: Decimal) -> tuple[Decimal, Decimal]:
    """(minutes, cost)"""
    if work.waits:
        return work.cycle_minutes, Decimal(0)
    cycles = quantity
    if work.capacity > 1:
        cycles = _EXACT.divide(quantity, work.capacity).to_integral_value(ROUND_CEILING, _EXACT)
    minutes = _EXACT.add(work.setup_minutes, _EXACT.multiply(work.cycle_minutes, cycles))
    if work.hourly_rate is not None:
        cost = _EXACT.divide(_EXACT.multiply(work.hourly_rate, minutes), Decimal(60))
    else:
        cost = _EXACT.add(work.fixed_cost, _EXACT.multiply(work.variable_cost, cycles))
    return minutes.quantize(_FOUR, context=_EXACT), cost.quantize(_FOUR, context=_EXACT)


def total(amounts: Sequence[Decimal]) -> Decimal:
    result = Decimal(0)
    for amount in amounts:
        result = _EXACT.add(result, amount)
    return result


def per_piece(amount: Decimal, pieces: Decimal) -> Decimal:
    return _EXACT.divide(amount, pieces).quantize(_FOUR, context=_EXACT)
