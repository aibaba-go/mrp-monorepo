"""The current company of a request or job (FR-PLAT-14).

The only place that decides it: `core/db.py` gives it to every transaction, and
`core/logging_setup.py` writes it into every log record. The caller must have checked that the
user may act in this company; the database only keeps the companies apart afterwards.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_tenant_var: ContextVar[uuid.UUID | None] = ContextVar("tenant_id", default=None)


def current_tenant() -> uuid.UUID | None:
    return _tenant_var.get()


@contextmanager
def company_scope(tenant_id: uuid.UUID | None) -> Iterator[None]:
    """Transactions that begin inside belong to this company; with None they see no business
    data. A transaction that is already open keeps its company."""
    token = _tenant_var.set(tenant_id)
    try:
        yield
    finally:
        _tenant_var.reset(token)
