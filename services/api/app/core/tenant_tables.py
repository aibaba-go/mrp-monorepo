"""The company table, and what every business table has in common (FR-PLAT-12, 13, 15).

A business table inherits TenantMixin, includes `tenant_id` in every unique constraint and in
every foreign key to another business table, and its migration runs `protect_table`.
`tools/check_tables.py` finds a table where one of these is missing.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import SCHEMA, Base

CURRENT_TENANT = text(f"{SCHEMA}.current_tenant_id()")


class Tenant(Base):
    __tablename__ = "tenant"
    __table_args__ = (CheckConstraint("status IN ('active', 'suspended')", name="status"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=func.uuidv7())
    name: Mapped[str] = mapped_column(Text)
    # Members cannot open a suspended company; its data stays (FR-ADM-03).
    status: Mapped[str] = mapped_column(Text, server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TenantMixin:
    # Its changes belong into the action log; `core/action_log.py` refuses to commit without.
    needs_record = True

    # The company is part of the key because keys are not subject to row-level security: with
    # `id` alone a duplicate would reveal another company's record.
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(Tenant.id), primary_key=True, server_default=CURRENT_TENANT, sort_order=-2
    )
    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=func.uuidv7(), sort_order=-1
    )


def protect_table(table: str, column: str = "tenant_id") -> list[str]:
    """SQL for a migration: mrp_app reaches only the rows of the current company. Merged
    migrations use this too, so its result must not change."""
    own = f"{column} = (SELECT {SCHEMA}.current_tenant_id())"
    return [
        f"ALTER TABLE {SCHEMA}.{table} ENABLE ROW LEVEL SECURITY, FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY company ON {SCHEMA}.{table} TO mrp_app USING ({own}) WITH CHECK ({own})",
    ]
