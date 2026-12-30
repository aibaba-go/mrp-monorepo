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


def take_counted(
    short: Decimal, lots: Sequence[tuple[Decimal, Decimal]], booked: Sequence[tuple[int, Decimal]]
) -> tuple[list[Decimal], list[Decimal]]:
    """`short` pieces are not there (BR-INV-016). `lots`: (left, booked) of each, in the order in
    which they are used; `booked`: (which lot, quantity) of each booking, the least urgent first.
    How much each booking gives up, and how much each lot loses: free goods go first."""
    free = [left - kept for left, kept in lots]
    lacking = short - sum(free, Decimal(0))
    given: list[Decimal] = []
    for lot, quantity in booked:
        given.append(max(min(quantity, lacking), Decimal(0)))
        free[lot] += given[-1]
        lacking -= given[-1]
    taken: list[Decimal] = []
    for available in free:
        taken.append(max(min(available, short), Decimal(0)))
        short -= taken[-1]
    return given, taken
