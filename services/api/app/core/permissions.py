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
    "customers": _ALL,  # also contacts and interactions
    "boms": _ALL,
    "routings": _ALL,
    "work_centers": _ALL,
    "vendors": _ALL,  # also purchase terms
    "costs": (READ, UPDATE),  # what we pay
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
    "exchange_rate",
    "inquiry",
    "interaction",
    "invitation",
    "item",
    "item_group",
    "member",
    "number_series",
    "purchase_term",
    "quotation",
    "role",
    "routing",
    "unit",
    "vendor",
    "work_center",
]
RECORD_KINDS: dict[RecordKind, str] = {
    "account": "members",
    "bom": "boms",
    "company": "members",
    "company_settings": "settings",
    "customer": "customers",
    "exchange_rate": "costs",
    "inquiry": "inquiries",
    "quotation": "quotations",
    "interaction": "customers",
    "invitation": "members",
    "item": "items",
    "item_group": "items",
    "member": "members",
    "number_series": "settings",
    "purchase_term": "vendors",
    "role": "roles",
    "routing": "routings",
    "unit": "items",
    "vendor": "vendors",
    "work_center": "work_centers",
}


def with_read(permissions: Iterable[str]) -> list[str]:
    """Changing something always includes seeing it."""
    given = set(permissions)
    return sorted(given | {f"{p.split(':')[0]}:{READ}" for p in given})
