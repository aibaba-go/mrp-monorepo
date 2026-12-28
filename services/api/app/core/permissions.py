"""The permissions that exist. A module adds its resources here with its first endpoint."""

from collections.abc import Iterable

READ, CREATE, UPDATE, DELETE = "read", "create", "update", "delete"
_ALL = (READ, CREATE, UPDATE, DELETE)

RESOURCES: dict[str, tuple[str, ...]] = {
    "members": _ALL,  # also invitations
    "roles": _ALL,
}

PERMISSIONS = frozenset(
    f"{name}:{action}" for name, actions in RESOURCES.items() for action in actions
)

# What the action log tells about: kind of record, and the resource whose readers may see it.
RECORD_KINDS = {
    "account": "members",
    "company": "members",
    "invitation": "members",
    "member": "members",
    "role": "roles",
}


def with_read(permissions: Iterable[str]) -> list[str]:
    """Changing something always includes seeing it."""
    given = set(permissions)
    return sorted(given | {f"{p.split(':')[0]}:{READ}" for p in given})
