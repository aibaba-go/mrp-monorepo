"""The nightly check of each company (FR-INV-18, 23).

A new table, and rights for the dispatcher to create a job without arguments in each company. Of the
companies it reads only what that needs, not their names. The previous version goes on without both.

Revision ID: 0020
Revises: 0019
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from app.core.tenant_tables import protect_table

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OF_THE_PLATFORM = "tenant_id IS NULL"
OF_A_SCHEDULE = "(payload = '{}'::jsonb AND dedupe_key IS NOT NULL)"


def _dispatcher_may_insert(check: str) -> None:
    op.execute("DROP POLICY dispatcher_insert ON mrp.job")
    op.execute(
        "CREATE POLICY dispatcher_insert ON mrp.job FOR INSERT TO mrp_dispatcher "
        f"WITH CHECK ({check})"
    )


def upgrade() -> None:
    op.create_table(
        "stock_check",
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            server_default=sa.text("mrp.current_tenant_id()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("found", sa.Integer(), nullable=False),
        sa.Column("differences", JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_stock_check"),
        sa.ForeignKeyConstraint(["tenant_id"], ["mrp.tenant.id"], name="fk_stock_check_tenant_id"),
        sa.UniqueConstraint("tenant_id", name="uq_stock_check_tenant_id"),
        schema="mrp",
    )
    for statement in protect_table("stock_check"):
        op.execute(statement)
    # The list of companies says whether there are differences, not which ones.
    op.execute("GRANT SELECT (tenant_id, found) ON mrp.stock_check TO mrp_auth")
    op.execute("CREATE POLICY auth_access ON mrp.stock_check FOR SELECT TO mrp_auth USING (true)")

    op.execute("GRANT SELECT (id, status, created_at) ON mrp.tenant TO mrp_dispatcher")
    op.execute(
        "CREATE POLICY dispatcher_read ON mrp.tenant FOR SELECT TO mrp_dispatcher USING (true)"
    )
    _dispatcher_may_insert(f"{OF_THE_PLATFORM} OR {OF_A_SCHEDULE}")


def downgrade() -> None:
    _dispatcher_may_insert(OF_THE_PLATFORM)
    op.execute("DROP POLICY dispatcher_read ON mrp.tenant")
    op.execute("REVOKE SELECT (id, status, created_at) ON mrp.tenant FROM mrp_dispatcher")
    op.drop_table("stock_check", schema="mrp")
