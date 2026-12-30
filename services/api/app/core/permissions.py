"""The permissions that exist. A module adds its resources here with its first endpoint."""

from collections.abc import Iterable
from typing import Literal

READ, CREATE, UPDATE, DELETE = "read", "create", "update", "delete"
_ALL = (READ, CREATE, UPDATE, DELETE)

RESOURCES: dict[str, tuple[str, ...]] = {
    "members": _ALL,  # also invitations
    "roles": _ALL,
    "items": _ALL,  # also groups and units
    "prices": (READ, UPDATE),  # what customers pay (P-14)
    "inquiries": _ALL,
    "quotations": _ALL,  # with their prices
    "customer_orders": _ALL,  # changing them needs prices:read as well
    "shipments": _ALL,  # sending and undoing need the stock as well
    "feedback": _ALL,  # what customers say after they got it
    "customers": _ALL,  # also contacts and interactions
    "boms": _ALL,
    "routings": _ALL,
    "work_centers": _ALL,
    "vendors": _ALL,  # also purchase terms
    "purchase_orders": _ALL,  # changing them needs costs:read as well
    "manufacturing_orders": _ALL,  # using parts and finishing need the stock as well
    "costs": (READ, UPDATE),  # what we pay
    "stock": _ALL,  # lots, locations, write-offs and the ledger
    "settings": (READ, UPDATE),
}

PERMISSIONS = frozenset(
    f"{name}:{action}" for name, actions in RESOURCES.items() for action in actions
)

# What the action log tells about: kind of record, and the resource whose readers may see it.
type RecordKind = Literal[
    "account",
    "bom",
    "company",
    "company_settings",
    "customer",
    "customer_order",
    "exchange_rate",
    "feedback",
    "inquiry",
    "interaction",
    "invitation",
    "item",
    "item_group",
    "location",
    "lot",
    "manufacturing_order",
    "member",
    "number_series",
    "purchase_order",
    "purchase_term",
    "quotation",
    "role",
    "routing",
    "shipment",
    "unit",
    "vendor",
    "work_center",
    "write_off",
]
RECORD_KINDS: dict[RecordKind, str] = {
    "account": "members",
    "bom": "boms",
    "company": "members",
    "company_settings": "settings",
    "customer": "customers",
    "customer_order": "customer_orders",
    "exchange_rate": "costs",
    "feedback": "feedback",
    "inquiry": "inquiries",
    "quotation": "quotations",
    "interaction": "customers",
    "invitation": "members",
    "item": "items",
    "item_group": "items",
    "location": "stock",
    "lot": "stock",
    "manufacturing_order": "manufacturing_orders",
    "member": "members",
    "number_series": "settings",
    "purchase_order": "purchase_orders",
    "purchase_term": "vendors",
    "role": "roles",
    "routing": "routings",
    "shipment": "shipments",
    "unit": "items",
    "vendor": "vendors",
    "work_center": "work_centers",
    "write_off": "stock",
}


def with_read(permissions: Iterable[str]) -> list[str]:
    """Changing something always includes seeing it."""
    given = set(permissions)
    return sorted(given | {f"{p.split(':')[0]}:{READ}" for p in given})
