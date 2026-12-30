"""Customer orders (FR-SAL), and the rights of existing companies.

Only new tables, and permissions that the previous version ignores.

Revision ID: 0016
Revises: 0015
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.tenant_tables import protect_table

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# As in the code of this version; later changes there must not change this migration.
READ = ["customer_orders:read"]
ALL = [
    "customer_orders:create",
    "customer_orders:delete",
    "customer_orders:read",
    "customer_orders:update",
]
ADDED = {
    "manager": ALL,
    "sales": ALL,
    "engineering": READ,
    "planning": READ,
    "purchasing": READ,
    "warehouse": READ,
    "viewer": READ,
}
TABLES = ("customer_order", "customer_order_line")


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


def _moment(name: str) -> sa.Column:
    return _column(name, sa.DateTime(timezone=True), nullable=True)


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _part_of(table: str, column: str, other: str, **more: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["tenant_id", column],
        [f"mrp.{other}.tenant_id", f"mrp.{other}.id"],
        name=f"fk_{table}_tenant_id_{column}",
        **more,
    )


def _tables() -> None:
    order, line = TABLES
    _company_table(
        order,
        _text("code"),
        _column("customer_id", sa.Uuid()),
        _column("quotation_id", sa.Uuid(), nullable=True),
        _column("quotation_number", sa.Integer(), nullable=True),
        _text("status"),
        _text("customer_reference", nullable=True),
        _column("manager_id", sa.Uuid(), nullable=True),
        _text("contact_name", nullable=True),
        _text("currency"),
        _text("language"),
        _column("tax_rate", sa.Numeric(5, 2)),
        _column("discount", sa.Numeric(5, 2)),
        _column("deliver_on", sa.Date(), nullable=True),
        _text("delivery_terms", nullable=True),
        _text("shipping_address", nullable=True),
        _column("payment_days", sa.Integer(), nullable=True),
        _text("payment_from"),
        _text("notes", nullable=True),
        _text("internal_notes", nullable=True),
        _column("gross", sa.Numeric(), nullable=True),
        _moment("confirmed_at"),
        _moment("deleted_at"),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.UniqueConstraint("tenant_id", "code", name="uq_customer_order_tenant_id_code"),
        _part_of(order, "customer_id", "customer"),
        _part_of(order, "quotation_id", "quotation"),
        _part_of(order, "manager_id", "membership", ondelete="SET NULL (manager_id)"),
        _check(order, "status", "status IN ('draft', 'confirmed', 'canceled')"),
        _check(order, "quotation", "(quotation_id IS NULL) = (quotation_number IS NULL)"),
        _check(order, "language", "language IN ('th', 'en')"),
        _check(order, "tax_rate", "tax_rate BETWEEN 0 AND 100"),
        _check(order, "discount", "discount BETWEEN 0 AND 100"),
        _check(order, "payment_days", "payment_days >= 0"),
        _check(order, "payment_from", "payment_from IN ('invoice_date', 'end_of_month')"),
        _check(order, "deleted", "deleted_at IS NULL OR status = 'draft'"),
    )
    _company_table(
        line,
        _column("order_id", sa.Uuid()),
        _column("place", sa.Integer()),
        _text("description"),
        _column("item_id", sa.Uuid(), nullable=True),
        _column("unit_id", sa.Uuid()),
        _column("quantity", sa.Numeric(18, 4)),
        _column("price", sa.Numeric(18, 4), nullable=True),
        _column("discount", sa.Numeric(5, 2)),
        _column("deliver_on", sa.Date(), nullable=True),
        _column("bom_id", sa.Uuid(), nullable=True),
        _column("bom_revision", sa.Integer(), nullable=True),
        _part_of(line, "order_id", "customer_order", ondelete="CASCADE"),
        _part_of(line, "unit_id", "unit"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "item_id", "unit_id"],
            ["mrp.item.tenant_id", "mrp.item.id", "mrp.item.unit_id"],
            name=f"fk_{line}_tenant_id_item_id_unit_id",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "bom_id", "item_id"],
            ["mrp.bom.tenant_id", "mrp.bom.id", "mrp.bom.item_id"],
            name=f"fk_{line}_tenant_id_bom_id_item_id",
        ),
        _check(line, "quantity", "quantity > 0"),
        _check(line, "price", "price >= 0"),
        _check(line, "discount", "discount BETWEEN 0 AND 100"),
        _check(line, "bom", "(bom_id IS NULL) = (bom_revision IS NULL)"),
    )


def upgrade() -> None:
    _tables()
    for table, column in (
        ("customer_order", "customer_id"),
        ("customer_order", "quotation_id"),
        ("customer_order", "manager_id"),
        ("customer_order", "deliver_on"),
        ("customer_order_line", "order_id"),
        ("customer_order_line", "item_id"),
        ("customer_order_line", "unit_id"),
        ("customer_order_line", "bom_id"),
    ):
        op.create_index(f"ix_{table}_{column}", table, ["tenant_id", column], schema="mrp")
    for table in TABLES:
        for statement in protect_table(table):
            op.execute(statement)
    more = sa.text(
        "UPDATE mrp.role SET version = version + 1, permissions = "
        "ARRAY(SELECT DISTINCT unnest(permissions || CAST(:added AS text[])) ORDER BY 1) "
        "WHERE preset = :preset"
    )
    # this account must see the roles of all companies
    op.execute("ALTER TABLE mrp.role NO FORCE ROW LEVEL SECURITY")
    for preset, added in ADDED.items():
        op.get_bind().execute(more, {"preset": preset, "added": added})
    op.execute("ALTER TABLE mrp.role FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table, schema="mrp")
    op.execute("ALTER TABLE mrp.role NO FORCE ROW LEVEL SECURITY")
    op.execute(
        "UPDATE mrp.role SET permissions = ARRAY(SELECT p FROM unnest(permissions) AS p "
        "WHERE split_part(p, ':', 1) <> 'customer_orders')"
    )
    op.execute("ALTER TABLE mrp.role FORCE ROW LEVEL SECURITY")
