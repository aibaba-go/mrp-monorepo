"""Bookings (FR-INV-04), and orders whose goods are ready (FR-SAL-07).

A new table, and a column with a default: the previous version goes on without them.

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
    op.add_column(
        "customer_order",
        sa.Column("goods_ready", sa.Boolean(), server_default=sa.false(), nullable=False),
        schema="mrp",
    )


def downgrade() -> None:
    op.drop_column("customer_order", "goods_ready", schema="mrp")
    op.drop_table("booking", schema="mrp")
