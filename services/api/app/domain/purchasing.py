"""Rules of vendors and purchase terms without a database (FR-VEN, BR-PUR-001)."""

import uuid
from decimal import ROUND_HALF_UP, Decimal


def thai_tax_id_fits(text: str) -> bool:
    """13 digits, of which the last one checks the others."""
    if len(text) != 13 or not (text.isascii() and text.isdigit()):
        return False
    *digits, check = map(int, text)
    weighted = sum(digit * (13 - n) for n, digit in enumerate(digits))
    return (11 - weighted % 11) % 10 == check


def price_per_unit(price: Decimal, conversion: Decimal) -> Decimal:
    """What one stock unit costs: a box of 40 for 400 is 10 each."""
    return (price / conversion).quantize(Decimal("0.000001"), ROUND_HALF_UP)


def rank(
    priority: int, price: Decimal, conversion: Decimal, rate: Decimal | None, term_id: uuid.UUID
) -> tuple[int, bool, Decimal, uuid.UUID]:
    """The best term has the lowest rank: highest priority, then lowest price of a stock unit in
    the currency of the company, then the oldest (IDs begin with the time). Without an exchange
    rate it is the last of its priority."""
    in_own = price_per_unit(price * (rate or 1), conversion)
    return -priority, rate is None, in_own if rate else Decimal(0), term_id
