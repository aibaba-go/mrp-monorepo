"""Rules of BOMs (BR-MFG-002)."""

from decimal import Decimal

import pytest

from app.domain.recipes import part_quantity


@pytest.mark.parametrize(
    ("per_piece", "pieces", "conversion", "quantity"),
    [
        ("500", "10", "1000", "5"),  # GC-MFG-02: 500 ml for each of 10, kept in litres
        ("2", "10", "1", "20"),
        ("0.0001", "0.5", "1", "0.0001"),  # half up
        ("1", "1", "3", "0.3333"),
    ],
)
def test_gc_mfg_02_quantity_of_a_part(per_piece, pieces, conversion, quantity):
    found = part_quantity(Decimal(per_piece), Decimal(pieces), Decimal(conversion))
    assert found == Decimal(quantity)


def test_many_levels_of_absurd_quantities():
    count = Decimal(1)
    for _ in range(20):
        count = part_quantity(Decimal("99999999999999.9999"), count)
    assert count > 10**279
