"""Rules of BOMs without a database (BR-MFG-002)."""

from decimal import Decimal

from app.domain import exact


def exact_quantity(
    per_piece: Decimal, pieces: Decimal, conversion: Decimal = Decimal(1)
) -> Decimal:
    """How much of a part `pieces` of the product need, in the stock unit of the part.
    `conversion`: so many of the unit of the line are one stock unit (1 l = 1000 ml)."""
    return exact.divide(exact.multiply(per_piece, pieces), conversion)


def part_quantity(per_piece: Decimal, pieces: Decimal, conversion: Decimal = Decimal(1)) -> Decimal:
    """As it is ordered and taken from stock."""
    return exact.rounded(exact_quantity(per_piece, pieces, conversion), 4)
