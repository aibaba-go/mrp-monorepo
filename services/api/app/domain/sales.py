"""Sums of a sales document, without a database (BR-SAL-001 to 004, 012)."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from app.domain import exact

_HUNDRED = Decimal(100)


def decimals_of(currency: str) -> int:
    """That amounts of a currency are rounded to (A-12)."""
    return 0 if currency == "JPY" else 2


def _without(percent: Decimal) -> Decimal:
    """10 % off leaves 0.9."""
    return exact.divide(exact.add(_HUNDRED, -percent), _HUNDRED)


def line_sum(quantity: Decimal, price: Decimal, discount: Decimal, decimals: int = 2) -> Decimal:
    return exact.rounded(exact.multiply(quantity, price, _without(discount)), decimals)


@dataclass(frozen=True)
class Sums:
    lines_total: Decimal
    discount: Decimal
    net: Decimal
    tax: Decimal
    gross: Decimal


def document(
    line_sums: Sequence[Decimal], discount: Decimal, tax_rate: Decimal, decimals: int = 2
) -> Sums:
    """`discount` and `tax_rate` in percent. The tax is rounded for each line, of which each has
    its share of the discount."""
    lines_total = _add(line_sums)
    taken = exact.rounded(exact.divide(exact.multiply(lines_total, discount), _HUNDRED), decimals)
    net = exact.add(lines_total, -taken)
    tax = Decimal(0)
    if lines_total:
        rate = exact.divide(exact.multiply(net, tax_rate), exact.multiply(lines_total, _HUNDRED))
        tax = _add([exact.rounded(exact.multiply(one, rate), decimals) for one in line_sums])
    return Sums(lines_total, taken, net, tax, exact.add(net, tax))


def _add(amounts: Sequence[Decimal]) -> Decimal:
    result = Decimal(0)
    for amount in amounts:
        result = exact.add(result, amount)
    return result


def suggested_price(
    unit_cost: Decimal, markup: Decimal, rate: Decimal, decimals: int = 2
) -> Decimal:
    """`rate`: what one unit of the currency of the price is worth in that of the cost."""
    factor = exact.divide(exact.add(_HUNDRED, markup), _HUNDRED)
    return exact.rounded(exact.divide(exact.multiply(unit_cost, factor), rate), decimals)


def margin(
    price: Decimal,
    line_discount: Decimal,
    discount: Decimal,
    rate: Decimal,
    unit_cost: Decimal,
) -> Decimal | None:
    """Percent of what the customer pays without tax; nothing for what is free."""
    paid = exact.multiply(price, _without(line_discount), _without(discount), rate)
    return share_left(paid, unit_cost)


def share_left(paid: Decimal, cost: Decimal) -> Decimal | None:
    if not paid:
        return None
    share = exact.divide(exact.multiply(exact.add(paid, -cost), _HUNDRED), paid)
    return exact.rounded(share, 1)
