"""Rules of vendors and purchase terms without a database (FR-VEN, BR-PUR-001)."""

import uuid
from decimal import Decimal

from app.domain import exact


def price_per_unit(price: Decimal, conversion: Decimal) -> Decimal:
    """What one stock unit costs: a box of 40 for 400 is 10 each."""
    return exact.rounded(exact.divide(price, conversion), 6)


def rank(
    priority: int, price: Decimal, conversion: Decimal, rate: Decimal | None, term_id: uuid.UUID
) -> tuple[int, bool, Decimal, uuid.UUID]:
    """The best term has the lowest rank: highest priority, then lowest price of a stock unit in
    the currency of the company, then the oldest (IDs begin with the time). Those without an
    exchange rate are the last of their priority; among them their own numbers count."""
    in_own = exact.multiply(price, rate or Decimal(1))
    return -priority, rate is None, price_per_unit(in_own, conversion), term_id


def order_quantity(
    needed: Decimal, conversion: Decimal, min_quantity: Decimal, *, whole_units: bool
) -> Decimal:
    """In units of the vendor (BR-PUR-003): 90 pieces are 3 boxes of 40."""
    quantity = max(exact.divide(needed, conversion), min_quantity)
    return exact.whole_up(quantity) if whole_units else exact.rounded_up(quantity, 4)


def cost_of_piece(
    price: Decimal,
    conversion: Decimal,
    discount: Decimal,
    rate: Decimal,
    fees_of_line: Decimal,
    pieces: Decimal,
) -> Decimal:
    """Of one stock unit in the currency of the company, not rounded (BR-CST-004): the price
    without the discount of the document, and the share of the fees."""
    left = exact.divide(exact.add(Decimal(100), -discount), Decimal(100))
    goods = exact.divide(exact.multiply(price, left), conversion)
    fees = exact.divide(fees_of_line, pieces) if pieces else Decimal(0)
    return exact.multiply(exact.add(goods, fees), rate)


def share_of(fees: Decimal, line_sum: Decimal, all_sums: Decimal) -> Decimal:
    """The fees go to the lines by what they cost."""
    return exact.divide(exact.multiply(fees, line_sum), all_sums) if all_sums else Decimal(0)
