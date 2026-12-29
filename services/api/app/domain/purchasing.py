"""Rules of vendors and purchase terms without a database (FR-VEN, BR-PUR-001)."""

import uuid
from decimal import Decimal

from app.domain import exact


def thai_tax_id_fits(text: str) -> bool:
    """13 digits, of which the last one checks the others."""
    if len(text) != 13 or not (text.isascii() and text.isdigit()):
        return False
    *digits, check = map(int, text)
    weighted = sum(digit * (13 - n) for n, digit in enumerate(digits))
    return (11 - weighted % 11) % 10 == check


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
