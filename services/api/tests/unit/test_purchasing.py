"""Rules of vendors and purchase terms (FR-VEN-02, 07, 08)."""

import uuid
from decimal import Decimal

import pytest

from app.domain.parties import thai_tax_id_fits
from app.domain.purchasing import price_per_unit, rank


@pytest.mark.parametrize(
    ("text", "fits"),
    [
        ("0105536000313", True),
        ("0105536000316", False),
        ("0107557000292", True),
        ("010553600031", False),
        ("๐๑๐๕๕๓๖๐๐๐๓๑๓", False),  # Thai digits
        ("", False),
    ],
)
def test_ac_ven_03_tax_id(text, fits):
    assert thai_tax_id_fits(text) is fits


@pytest.mark.parametrize(
    ("price", "conversion", "one"),
    [("400", "40", "10"), ("1", "3", "0.333333"), ("2", "3", "0.666667"), ("0", "5", "0")],
)
def test_ac_ven_13_price_of_one(price, conversion, one):
    assert price_per_unit(Decimal(price), Decimal(conversion)) == Decimal(one)


def test_the_extremes_have_a_price_too():
    assert price_per_unit(Decimal("99999999999999.9999"), Decimal("0.00000001")) > 10**21


OLD, NEW = uuid.UUID(int=1), uuid.UUID(int=2)
ONE = Decimal(1)


def test_ac_ven_15_a_box_and_a_piece():
    assert rank(10, Decimal(400), Decimal(40), ONE, NEW) < rank(10, Decimal(12), ONE, ONE, OLD)


def test_ac_ven_16_priority_comes_first():
    assert rank(20, Decimal(5), ONE, ONE, NEW) < rank(10, Decimal(4), ONE, ONE, OLD)


def test_then_the_oldest():
    assert rank(10, Decimal(5), ONE, ONE, OLD) < rank(10, Decimal(5), ONE, ONE, NEW)


def test_ac_ven_21_other_currencies():
    yuan = Decimal("4.85")
    baht_12, yuan_2 = rank(10, Decimal(12), ONE, ONE, OLD), rank(10, Decimal("2.1"), ONE, yuan, NEW)
    assert yuan_2 < baht_12
    unknown = rank(10, Decimal("2.1"), ONE, None, OLD)
    assert baht_12 < unknown < rank(9, Decimal(1), ONE, ONE, OLD)
    # between two that are not known their own numbers count
    cheaper = rank(10, Decimal(2), ONE, None, NEW)
    assert cheaper < unknown


def test_an_absurd_rate_is_no_error():
    assert rank(1, Decimal(1000), Decimal("0.00000001"), Decimal(999_999_999_999), OLD)[2] > 10**22
