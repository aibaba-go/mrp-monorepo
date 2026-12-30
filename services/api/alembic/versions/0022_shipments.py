"""Shipments (FR-SHP), and the rights of existing companies.

New tables, and columns with defaults: the previous version goes on without them. An order of which
everything has left is still `confirmed` for it.

Revision ID: 0022
Revises: 0021
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from app.core.tenant_tables import protect_table

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# As in the code of this version; later changes there must not change this migration.
READ = ["shipments:read"]
ALL = [f"shipments:{action}" for action in ("create", "delete", "read", "update")]
ADDED = {
    "manager": ALL,
    "sales": ALL,
    "warehouse": ALL,
    "engineering": READ,
    "planning": READ,
    "purchasing": READ,
    "viewer": READ,
}
SHIPMENT, LINE = "shipment", "shipment_line"
REASONS = (
    *("manual", "count", "cancel", "write_off", "undo", "relocation", "revaluation", "purchase"),
    *("production", "consumption"),
)


def _company_table(name: str, *columns: sa.schema.SchemaItem) -> None:
    op.create_table(
        name,
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            server_default=sa.text("mrp.current_tenant_id()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        *columns,
        sa.PrimaryKeyConstraint("tenant_id", "id", name=f"pk_{name}"),
        sa.ForeignKeyConstraint(["tenant_id"], ["mrp.tenant.id"], name=f"fk_{name}_tenant_id"),
        schema="mrp",
    )


def _column(name: str, kind: sa.types.TypeEngine, *, nullable: bool = False) -> sa.Column:
    return sa.Column(name, kind, nullable=nullable)


def _text(name: str, *, nullable: bool = False) -> sa.Column:
    return _column(name, sa.Text(), nullable=nullable)


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _part_of(table: str, column: str, other: str, **more: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["tenant_id", column],
        [f"mrp.{other}.tenant_id", f"mrp.{other}.id"],
        name=f"fk_{table}_tenant_id_{column}",
        **more,
    )


def _choices(table: str, column: str, values: Sequence[str]) -> None:
    listed = ", ".join(f"'{value}'" for value in values)
    name = op.f(f"ck_{table}_{column}")
    op.drop_constraint(name, table, schema="mrp")
    op.create_check_constraint(name, table, f"{column} IN ({listed})", schema="mrp")


def _tables() -> None:
    _company_table(
        SHIPMENT,
        _text("code"),
        _column("order_id", sa.Uuid()),
        _text("status"),
        _column("ship_on", sa.Date(), nullable=True),
        _column("shipped_at", sa.DateTime(timezone=True), nullable=True),
        _text("address", nullable=True),
        _text("tracking_no", nullable=True),
        _text("notes", nullable=True),
        _column("document", JSONB(), nullable=True),
        _column("delivered_on", sa.Date(), nullable=True),
        _text("received_by", nullable=True),
        _text("delivery_note", nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.UniqueConstraint("tenant_id", "code", name=f"uq_{SHIPMENT}_tenant_id_code"),
        _part_of(SHIPMENT, "order_id", "customer_order"),
        _check(SHIPMENT, "status", "status IN ('new', 'shipped', 'canceled')"),
        _check(SHIPMENT, "shipped", "(status = 'shipped') = (shipped_at IS NOT NULL)"),
        _check(
            SHIPMENT,
            "delivered",
            "delivered_on IS NOT NULL OR (received_by IS NULL AND delivery_note IS NULL)",
        ),
        _check(SHIPMENT, "delivery", "delivered_on IS NULL OR status = 'shipped'"),
    )
    _company_table(
        LINE,
        _column("shipment_id", sa.Uuid()),
        _column("order_line_id", sa.Uuid(), nullable=True),
        _text("description"),
        _column("item_id", sa.Uuid(), nullable=True),
        _column("unit_id", sa.Uuid()),
        _column("lot_id", sa.Uuid(), nullable=True),
        _column("quantity", sa.Numeric(18, 4)),
        _part_of(LINE, "shipment_id", SHIPMENT, ondelete="CASCADE"),
        _part_of(LINE, "order_line_id", "customer_order_line", ondelete="SET NULL (order_line_id)"),
        _part_of(LINE, "unit_id", "unit"),
        _part_of(LINE, "lot_id", "lot"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "item_id", "unit_id"],
            ["mrp.item.tenant_id", "mrp.item.id", "mrp.item.unit_id"],
            name=f"fk_{LINE}_tenant_id_item_id_unit_id",
        ),
        _check(LINE, "quantity", "quantity > 0"),
    )


def upgrade() -> None:
    _choices("stock_move", "reason", [*REASONS, "shipment"])
    op.add_column(
        "customer_order",
        sa.Column("is_shipped", sa.Boolean(), server_default=sa.false(), nullable=False),
        schema="mrp",
    )
    op.add_column(
        "customer_order_line",
        sa.Column("shipped", sa.Numeric(18, 4), server_default="0", nullable=False),
        schema="mrp",
    )
    op.create_check_constraint(
        op.f("ck_customer_order_line_shipped"),
        "customer_order_line",
        "shipped BETWEEN 0 AND quantity",
        schema="mrp",
    )
    _tables()
    for table, column in (
        (SHIPMENT, "order_id"),
        *((LINE, name) for name in ("shipment_id", "order_line_id", "lot_id", "item_id")),
        (LINE, "unit_id"),
    ):
        op.create_index(f"ix_{table}_{column}", table, ["tenant_id", column], schema="mrp")
    for table in (SHIPMENT, LINE):
        for statement in protect_table(table):
            op.execute(statement)
    more = sa.text(
        "UPDATE mrp.role SET version = version + 1, permissions = "
        "ARRAY(SELECT DISTINCT unnest(permissions || CAST(:added AS text[])) ORDER BY 1) "
        "WHERE preset = :preset"
    )
    # this account must see the rows of all companies
    op.execute("ALTER TABLE mrp.role NO FORCE ROW LEVEL SECURITY")
    for preset, added in ADDED.items():
        op.get_bind().execute(more, {"preset": preset, "added": added})
    op.execute("ALTER TABLE mrp.role FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table(LINE, schema="mrp")
    op.drop_table(SHIPMENT, schema="mrp")
    op.drop_column("customer_order_line", "shipped", schema="mrp")
    op.drop_column("customer_order", "is_shipped", schema="mrp")
    for table in ("role", "stock_move"):
        op.execute(f"ALTER TABLE mrp.{table} NO FORCE ROW LEVEL SECURITY")
    # what has left counts as moved by hand; the figures of the lots stay
    op.execute("UPDATE mrp.stock_move SET reason = 'manual' WHERE reason = 'shipment'")
    op.execute(
        "UPDATE mrp.role SET permissions = ARRAY(SELECT p FROM unnest(permissions) AS p "
        "WHERE split_part(p, ':', 1) <> 'shipments')"
    )
    for table in ("role", "stock_move"):
        op.execute(f"ALTER TABLE mrp.{table} FORCE ROW LEVEL SECURITY")
    _choices("stock_move", "reason", REASONS)
