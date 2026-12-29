"""Rules of items (FR-ITM-01, 11, 13) and decimals as text (BR-GEN-001)."""

from decimal import Decimal

import pytest
from pydantic import TypeAdapter, ValidationError

from app.core.fields import Quantity, plain
from app.domain.items import check_digit_fits, may_become, without_irrelevant


@pytest.mark.parametrize(
    ("barcode", "fits"),
    [
        ("4006381333931", True),  # EAN-13
        ("4006381333932", False),
        ("96385074", True),  # EAN-8
        ("96385075", False),
        ("036000291452", True),  # UPC-A
        ("10012345678902", True),  # GTIN-14
        ("123456789", True),  # no GS1 length
        ("TBL-01", True),
        ("๑๒๓๔๕๖๗๘", True),  # Thai digits are text
    ],
)
def test_ac_itm_15_check_digit(barcode, fits):
    assert check_digit_fits(barcode) is fits


def test_ac_itm_11_only_a_draft_changes_its_state():
    assert may_become("draft", "active")
    assert not may_become("active", "draft")
    assert may_become("active", "active") and may_become("draft", "draft")


def test_ac_itm_10_what_has_no_meaning_is_emptied():
    made = {
        "source": "made",
        "is_stocked": True,
        "reorder_point": Decimal(5),
        "min_production_quantity": Decimal(10),
        "separate_order": True,
    }
    assert without_irrelevant(made) == made
    purchased = without_irrelevant(made | {"source": "purchased"})
    assert purchased["min_production_quantity"] is None and purchased["separate_order"] is False
    assert purchased["reorder_point"] == 5
    assert without_irrelevant(made | {"is_stocked": False})["reorder_point"] is None


@pytest.mark.parametrize(
    ("value", "text"),
    [("70.0000", "70"), ("0.5000", "0.5"), ("1000", "1000"), ("0.0000", "0"), ("1E+3", "1000")],
)
def test_br_gen_001_plain(value, text):
    assert plain(Decimal(value)) == text


@pytest.mark.parametrize(
    "value",
    [70, 0.1, "-1", "1e5", "NaN", " 1", "1,5", "", "70.12345", "123456789012345", "1\n", True],
)
def test_ac_itm_07_no_quantity(value):
    with pytest.raises(ValidationError):
        TypeAdapter(Quantity).validate_python(value)


def test_ac_itm_09_exact():
    quantity = TypeAdapter(Quantity)
    for text in ("1234567890.1234", "0.1", "99999999999999.9999"):
        assert quantity.dump_json(quantity.validate_json(f'"{text}"')) == f'"{text}"'.encode()
