"""Purchase orders, goods that are expected (FR-PUR), and the rights of existing companies.

New tables, and columns with defaults: the previous version goes on without them. Nothing of
expected goods is on hand for it either, as their quantity is 0.

Revision ID: 0018
Revises: 0017
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.tenant_tables import protect_table

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# As in the code of this version; later changes there must not change this migration.
READ = ["purchase_orders:read"]
ALL = [
    "purchase_orders:create",
    "purchase_orders:delete",
    "purchase_orders:read",
    "purchase_orders:update",
]
ADDED = {
    "manager": ALL,
    "purchasing": ALL,
    "sales": READ,
    "engineering": READ,
    "planning": READ,
    "warehouse": READ,
    "viewer": READ,
}
ORDER, LINE = "purchase_order", "purchase_order_line"
SOURCES = ("manual", "count")
REASONS = ("manual", "count", "cancel", "write_off", "undo", "relocation", "revaluation")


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
        ORDER,
        _text("code"),
        _column("vendor_id", sa.Uuid()),
        _text("status"),
        _text("vendor_reference", nullable=True),
        _column("manager_id", sa.Uuid(), nullable=True),
        _text("currency"),
        _column("exchange_rate", sa.Numeric(18, 6), nullable=True),
        _column("tax_rate", sa.Numeric(5, 2)),
        _column("discount", sa.Numeric(5, 2)),
        _column("fees", sa.Numeric(16, 2)),
        _column("ordered_on", sa.Date(), nullable=True),
        _column("expected_on", sa.Date(), nullable=True),
        _text("notes", nullable=True),
        _text("internal_notes", nullable=True),
        _column("gross", sa.Numeric(), nullable=True),
        _column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.UniqueConstraint("tenant_id", "code", name=f"uq_{ORDER}_tenant_id_code"),
        _part_of(ORDER, "vendor_id", "vendor"),
        _part_of(ORDER, "manager_id", "membership", ondelete="SET NULL (manager_id)"),
        _check(ORDER, "status", "status IN ('new', 'ordered', 'received', 'canceled')"),
        _check(ORDER, "exchange_rate", "exchange_rate > 0"),
        _check(ORDER, "tax_rate", "tax_rate BETWEEN 0 AND 100"),
        _check(ORDER, "discount", "discount BETWEEN 0 AND 100"),
        _check(ORDER, "fees", "fees >= 0"),
        _check(ORDER, "deleted", "deleted_at IS NULL OR status = 'new'"),
    )
    _company_table(
        LINE,
        _column("order_id", sa.Uuid()),
        _column("place", sa.Integer()),
        _text("description"),
        _column("item_id", sa.Uuid(), nullable=True),
        _column("unit_id", sa.Uuid()),
        _text("vendor_part_no", nullable=True),
        _column("quantity", sa.Numeric(18, 4)),
        _text("vendor_unit", nullable=True),
        _column("conversion", sa.Numeric(18, 8)),
        _column("price", sa.Numeric(18, 4), nullable=True),
        _column("expected_on", sa.Date(), nullable=True),
        _column("lot_id", sa.Uuid(), nullable=True),
        _column("received_at", sa.DateTime(timezone=True), nullable=True),
        _column("ordered_quantity", sa.Numeric(18, 4), nullable=True),
        _part_of(LINE, "order_id", ORDER, ondelete="CASCADE"),
        _part_of(LINE, "unit_id", "unit"),
        _part_of(LINE, "lot_id", "lot"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "item_id", "unit_id"],
            ["mrp.item.tenant_id", "mrp.item.id", "mrp.item.unit_id"],
            name=f"fk_{LINE}_tenant_id_item_id_unit_id",
        ),
        _check(LINE, "quantity", "quantity > 0"),
        _check(LINE, "price", "price >= 0"),
        _check(LINE, "conversion", "conversion > 0"),
        _check(LINE, "vendor_unit", "vendor_unit IS NOT NULL OR conversion = 1"),
    )


def upgrade() -> None:
    op.add_column(
        "lot", _column("expected_quantity", sa.Numeric(18, 4), nullable=True), schema="mrp"
    )
    op.add_column("lot", _column("expected_on", sa.Date(), nullable=True), schema="mrp")
    op.create_check_constraint(
        op.f("ck_lot_expected"),
        "lot",
        "(expected_quantity IS NULL) = (expected_on IS NULL) AND (expected_quantity IS NULL "
        "OR (expected_quantity > 0 AND quantity = 0 AND status = 'received'))",
        schema="mrp",
    )
    _choices("lot", "source", [*SOURCES, "purchase"])
    _choices("stock_move", "reason", [*REASONS, "purchase"])
    op.add_column(
        "customer_order",
        sa.Column("goods_booked", sa.Boolean(), server_default=sa.false(), nullable=False),
        schema="mrp",
    )
    _tables()
    for table, column in (
        (ORDER, "vendor_id"),
        (ORDER, "manager_id"),
        (ORDER, "expected_on"),
        (LINE, "order_id"),
        (LINE, "item_id"),
        (LINE, "unit_id"),
        (LINE, "lot_id"),
    ):
        op.create_index(f"ix_{table}_{column}", table, ["tenant_id", column], schema="mrp")
    for table in (ORDER, LINE):
        for statement in protect_table(table):
            op.execute(statement)
    more = sa.text(
        "UPDATE mrp.role SET version = version + 1, permissions = "
        "ARRAY(SELECT DISTINCT unnest(permissions || CAST(:added AS text[])) ORDER BY 1) "
        "WHERE preset = :preset"
    )
    # this account must see the rows of all companies
    for table in ("role", "customer_order"):
        op.execute(f"ALTER TABLE mrp.{table} NO FORCE ROW LEVEL SECURITY")
    # until now everything that was booked was there
    op.execute("UPDATE mrp.customer_order SET goods_booked = true WHERE goods_ready")
    for preset, added in ADDED.items():
        op.get_bind().execute(more, {"preset": preset, "added": added})
    for table in ("role", "customer_order"):
        op.execute(f"ALTER TABLE mrp.{table} FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table(LINE, schema="mrp")
    op.drop_table(ORDER, schema="mrp")
    op.drop_column("customer_order", "goods_booked", schema="mrp")
    tables = ("role", "lot", "booking", "stock_move")
    for table in tables:
        op.execute(f"ALTER TABLE mrp.{table} NO FORCE ROW LEVEL SECURITY")
    op.execute(
        "DELETE FROM mrp.booking USING mrp.lot WHERE lot.tenant_id = booking.tenant_id "
        "AND lot.id = booking.lot_id AND lot.expected_quantity IS NOT NULL"
    )
    op.execute("UPDATE mrp.stock_move SET reason = 'manual' WHERE reason = 'purchase'")
    op.drop_constraint(op.f("ck_lot_expected"), "lot", schema="mrp")
    op.execute("UPDATE mrp.lot SET status = 'canceled' WHERE expected_quantity IS NOT NULL")
    op.execute("UPDATE mrp.lot SET source = 'manual' WHERE source = 'purchase'")
    op.execute(
        "UPDATE mrp.role SET permissions = ARRAY(SELECT p FROM unnest(permissions) AS p "
        "WHERE split_part(p, ':', 1) <> 'purchase_orders')"
    )
    for table in tables:
        op.execute(f"ALTER TABLE mrp.{table} FORCE ROW LEVEL SECURITY")
    _choices("lot", "source", SOURCES)
    _choices("stock_move", "reason", REASONS)
    op.drop_column("lot", "expected_on", schema="mrp")
    op.drop_column("lot", "expected_quantity", schema="mrp")
