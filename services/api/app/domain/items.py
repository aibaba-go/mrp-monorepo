"""Rules of items without a database (FR-ITM-01, 11, 13)."""

from collections.abc import Mapping
from typing import Any

DRAFT, ACTIVE = "draft", "active"


def may_become(before: str, after: str) -> bool:
    """A draft may become active. Back is not possible: orders may use the item by then."""
    return before == after or (before, after) == (DRAFT, ACTIVE)


def irrelevant(item: Mapping[str, Any]) -> dict[str, Any]:
    """The fields that have no meaning for such an item, with their empty values: nobody watches
    the stock of something that is not kept in stock, and what is bought is not produced."""
    empty: dict[str, Any] = {}
    if not item["is_stocked"]:
        empty["reorder_point"] = None
    if item["source"] == "purchased":
        empty |= {"min_production_quantity": None, "separate_order": False}
    return empty


def check_digit_fits(barcode: str) -> bool:
    """The last digit of a GS1 number (8, 12, 13 or 14 digits); any other text is fine."""
    if len(barcode) not in (8, 12, 13, 14) or not (barcode.isascii() and barcode.isdigit()):
        return True
    *digits, check = map(int, barcode)
    weighted = sum(d * (1 if n % 2 else 3) for n, d in enumerate(reversed(digits)))
    return (weighted + check) % 10 == 0
