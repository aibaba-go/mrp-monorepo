"""Bookings (FR-INV-04), and orders whose goods are ready (FR-SAL-07).

A new table, and one more state that only the new version writes.

Revision ID: 0017
Revises: 0016
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.tenant_tables import protect_table

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _states(*states: str) -> None:
    listed = ", ".join(f"'{state}'" for state in states)
    name = op.f("ck_customer_order_status")
    op.drop_constraint(name, "customer_order", schema="mrp")
    op.create_check_constraint(name, "customer_order", f"status IN ({listed})", schema="mrp")


def upgrade() -> None:
    op.create_table(
        "booking",
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            server_default=sa.text("mrp.current_tenant_id()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("lot_id", sa.Uuid(), nullable=True),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("line_id", sa.Uuid(), nullable=False),
        sa.Column("needed_on", sa.Date(), nullable=True),
        sa.Column("asked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_booking"),
        sa.ForeignKeyConstraint(["tenant_id"], ["mrp.tenant.id"], name="fk_booking_tenant_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "item_id"],
            ["mrp.item.tenant_id", "mrp.item.id"],
            name="fk_booking_tenant_id_item_id",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "lot_id"],
            ["mrp.lot.tenant_id", "mrp.lot.id"],
            name="fk_booking_tenant_id_lot_id",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "line_id",
            "lot_id",
            name="uq_booking_tenant_id_line_id_lot_id",
            postgresql_nulls_not_distinct=True,
        ),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_booking_quantity")),
        schema="mrp",
    )
    for column in ("item_id", "lot_id", "order_id"):
        op.create_index(f"ix_booking_{column}", "booking", ["tenant_id", column], schema="mrp")
    for statement in protect_table("booking"):
        op.execute(statement)
    _states("draft", "confirmed", "ready", "canceled")


def downgrade() -> None:
    op.execute("ALTER TABLE mrp.customer_order NO FORCE ROW LEVEL SECURITY")
    op.execute("UPDATE mrp.customer_order SET status = 'confirmed' WHERE status = 'ready'")
    op.execute("ALTER TABLE mrp.customer_order FORCE ROW LEVEL SECURITY")
    _states("draft", "confirmed", "canceled")
    op.drop_table("booking", schema="mrp")
