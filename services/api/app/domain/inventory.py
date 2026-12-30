"""Rules of stock without a database (BR-INV, BR-CST-011)."""

from collections.abc import Sequence
from decimal import Decimal

from app.domain import exact


def value_of(quantity: Decimal, unit_cost: Decimal) -> Decimal:
    return exact.rounded(exact.multiply(quantity, unit_cost), 2)


def value_out(quantity: Decimal, left: Decimal, value: Decimal, unit_cost: Decimal) -> Decimal:
    """What `quantity` of the `left` pieces are worth, which are worth `value` together. The last
    ones take whatever is left, so that nothing never has a value (BR-CST-011)."""
    if quantity == left:
        return value
    return min(value_of(quantity, unit_cost), value)


def average_cost(on_hand: Decimal, value: Decimal) -> Decimal:
    """Of one piece of what is there (BR-CST-002)."""
    return exact.rounded(exact.divide(value, on_hand), 6) if on_hand else Decimal(0)


def take_in_order(wanted: Decimal, lots: Sequence[Decimal]) -> list[Decimal]:
    """How much of each lot, in the order of the lots; no more lots than are needed. `wanted` is
    never more than they have together."""
    taken: list[Decimal] = []
    for left in lots:
        if wanted <= 0:
            break
        taken.append(min(wanted, left))
        wanted -= taken[-1]
    return taken
