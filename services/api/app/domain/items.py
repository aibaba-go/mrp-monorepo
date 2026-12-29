"""Rules of items without a database (FR-ITM-01, 11, 13)."""

from collections.abc import Mapping
from typing import Any

DRAFT, ACTIVE = "draft", "active"


def may_become(before: str, after: str) -> bool:
    """A draft may become active. Back is not possible: orders may use the item by then."""
    return before == after or (before, after) == (DRAFT, ACTIVE)


def without_irrelevant(item: Mapping[str, Any]) -> dict[str, Any]:
    """Empties what has no meaning for such an item: nobody watches the stock of something that
    is not kept in stock, and what is bought is not produced."""
    result = dict(item)
    if not result["is_stocked"]:
        result["reorder_point"] = None
    if result["source"] == "purchased":
        result["min_production_quantity"] = None
        result["separate_order"] = False
    return result


def check_digit_fits(barcode: str) -> bool:
    """The last digit of a GS1 number (8, 12, 13 or 14 digits); any other text is fine."""
    if len(barcode) not in (8, 12, 13, 14) or not (barcode.isascii() and barcode.isdigit()):
        return True
    *digits, check = map(int, barcode)
    weighted = sum(d * (1 if n % 2 else 3) for n, d in enumerate(reversed(digits)))
    return (weighted + check) % 10 == 0
