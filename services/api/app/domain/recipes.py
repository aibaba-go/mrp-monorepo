"""Rules of BOMs without a database (BR-MFG-002)."""

from decimal import ROUND_HALF_UP, Context, Decimal

# Quantities multiply from level to level; an absurd one must not break the calculation.
_EXACT = Context(prec=500, rounding=ROUND_HALF_UP)


def part_quantity(per_piece: Decimal, pieces: Decimal, conversion: Decimal = Decimal(1)) -> Decimal:
    """How much of a part `pieces` of the product need, in the stock unit of the part.
    `conversion`: so many of the unit of the line are one stock unit (1 l = 1000 ml)."""
    exact = _EXACT.divide(_EXACT.multiply(per_piece, pieces), conversion)
    return exact.quantize(Decimal("0.0001"), context=_EXACT)
