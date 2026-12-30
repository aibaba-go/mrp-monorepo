"""Decimal arithmetic for quantities and money. Rounds only where a rule says so, half up; and has
room for absurd input, which must give an absurd result and not an error."""

from decimal import ROUND_CEILING, ROUND_HALF_UP, Context, Decimal

_ROOM = Context(prec=500, rounding=ROUND_HALF_UP)


def add(a: Decimal, b: Decimal) -> Decimal:
    return _ROOM.add(a, b)


def multiply(first: Decimal, *others: Decimal) -> Decimal:
    for other in others:
        first = _ROOM.multiply(first, other)
    return first


def divide(a: Decimal, b: Decimal) -> Decimal:
    return _ROOM.divide(a, b)


def rounded(value: Decimal, decimals: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-decimals), context=_ROOM)


def rounded_up(value: Decimal, decimals: int) -> Decimal:
    factor = Decimal(1).scaleb(decimals)
    return rounded(divide(whole_up(multiply(value, factor)), factor), decimals)


def whole_up(value: Decimal) -> Decimal:
    """The next whole number. 2 that was made of 3 × 0.666…7 is 2, not 3."""
    return rounded(value, 20).to_integral_value(ROUND_CEILING, _ROOM)
