"""Manufacturing orders, goods that orders use, and the rights of existing companies (FR-MFG).

New tables, and a column with a default: the previous version goes on without them.

Revision ID: 0021
Revises: 0020
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.tenant_tables import protect_table

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# As in the code of this version; later changes there must not change this migration.
READ = ["manufacturing_orders:read"]
ALL = [f"manufacturing_orders:{action}" for action in ("create", "delete", "read", "update")]
ADDED = {
    "manager": ALL,
    "planning": ALL,
    "sales": READ,
    "engineering": READ,
    "purchasing": READ,
    "warehouse": READ,
    "viewer": READ,
}
ORDER, PART = "manufacturing_order", "manufacturing_part"
OPERATION, USE = "manufacturing_operation", "lot_use"
SOURCES = ("manual", "count", "purchase")
REASONS = (
    *("manual", "count", "cancel", "write_off", "undo", "relocation", "revaluation", "purchase"),
)
QUANTITY = sa.Numeric(18, 4)
AT = sa.DateTime(timezone=True)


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


def _of_item(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["tenant_id", "item_id", "unit_id"],
        ["mrp.item.tenant_id", "mrp.item.id", "mrp.item.unit_id"],
        name=f"fk_{table}_tenant_id_item_id_unit_id",
    )


def _tables() -> None:
    _company_table(
        ORDER,
        _text("code"),
        _column("item_id", sa.Uuid()),
        _column("unit_id", sa.Uuid()),
        _column("quantity", QUANTITY),
        _column("bom_id", sa.Uuid(), nullable=True),
        _column("bom_revision", sa.Integer(), nullable=True),
        _column("lot_id", sa.Uuid()),
        _column("parent_id", sa.Uuid(), nullable=True),
        _text("status"),
        _column("starts_on", sa.Date(), nullable=True),
        _column("due_on", sa.Date()),
        _column("manager_id", sa.Uuid(), nullable=True),
        _text("notes", nullable=True),
        _column("started_at", AT, nullable=True),
        _column("finished_at", AT, nullable=True),
        _column("made_quantity", QUANTITY, nullable=True),
        _column("cost", sa.Numeric(18, 2), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.UniqueConstraint("tenant_id", "code", name=f"uq_{ORDER}_tenant_id_code"),
        _of_item(ORDER),
        sa.ForeignKeyConstraint(
            ["tenant_id", "bom_id", "item_id"],
            ["mrp.bom.tenant_id", "mrp.bom.id", "mrp.bom.item_id"],
            name=f"fk_{ORDER}_tenant_id_bom_id_item_id",
        ),
        _part_of(ORDER, "lot_id", "lot"),
        _part_of(ORDER, "parent_id", ORDER),
        _part_of(ORDER, "manager_id", "membership", ondelete="SET NULL (manager_id)"),
        _check(ORDER, "status", "status IN ('new', 'in_progress', 'done', 'canceled')"),
        _check(ORDER, "quantity", "quantity > 0"),
        _check(ORDER, "bom", "(bom_id IS NULL) = (bom_revision IS NULL)"),
        _check(
            ORDER,
            "done",
            "(status = 'done') = (made_quantity IS NOT NULL AND finished_at IS NOT NULL "
            "AND cost IS NOT NULL)",
        ),
    )
    _company_table(
        PART,
        _column("order_id", sa.Uuid()),
        _column("place", sa.Integer()),
        _column("item_id", sa.Uuid()),
        _column("unit_id", sa.Uuid()),
        _column("quantity", QUANTITY),
        _column("per_piece", QUANTITY, nullable=True),
        _column("conversion", sa.Numeric(18, 8), nullable=True),
        _column("owed_cost", sa.Numeric(18, 6), nullable=True),
        _part_of(PART, "order_id", ORDER, ondelete="CASCADE"),
        _of_item(PART),
        _check(PART, "quantity", "quantity > 0"),
        _check(PART, "per_piece", "(per_piece IS NULL) = (conversion IS NULL)"),
        _check(PART, "recipe", "per_piece > 0 AND conversion > 0"),
    )
    _company_table(
        OPERATION,
        _column("order_id", sa.Uuid()),
        _column("place", sa.Integer()),
        _column("work_center_id", sa.Uuid()),
        _text("work_center_name"),
        _text("description"),
        _column("waits", sa.Boolean()),
        *(_column(name, QUANTITY) for name in ("setup_minutes", "cycle_minutes", "capacity")),
        _column("fixed_cost", QUANTITY),
        _column("variable_cost", QUANTITY),
        _column("hourly_rate", QUANTITY, nullable=True),
        _part_of(OPERATION, "order_id", ORDER, ondelete="CASCADE"),
        _part_of(OPERATION, "work_center_id", "work_center"),
    )
    _company_table(
        USE,
        _column("lot_id", sa.Uuid()),
        _text("order_kind"),
        _column("order_id", sa.Uuid()),
        _column("line_id", sa.Uuid()),
        _column("quantity", QUANTITY),
        _column("unit_cost", sa.Numeric(18, 6)),
        _column("value", sa.Numeric(30, 2)),
        _part_of(USE, "lot_id", "lot"),
        _check(USE, "quantity", "quantity > 0"),
        _check(USE, "value", "value >= 0"),
    )


def upgrade() -> None:
    _choices("lot", "source", [*SOURCES, "production"])
    _choices("stock_move", "reason", [*REASONS, "production", "consumption"])
    op.add_column(
        "booking",
        sa.Column("order_kind", sa.Text(), server_default="customer_order", nullable=False),
        schema="mrp",
    )
    _tables()
    for table, column in (
        *((ORDER, name) for name in ("item_id", "bom_id", "lot_id", "parent_id")),
        *((ORDER, name) for name in ("manager_id", "due_on")),
        *((PART, name) for name in ("order_id", "item_id")),
        *((OPERATION, name) for name in ("order_id", "work_center_id")),
        *((USE, name) for name in ("lot_id", "line_id")),
    ):
        op.create_index(f"ix_{table}_{column}", table, ["tenant_id", column], schema="mrp")
    for table in (ORDER, PART, OPERATION, USE):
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
    for table in (USE, OPERATION, PART, ORDER):
        op.drop_table(table, schema="mrp")
    tables = ("role", "lot", "booking", "stock_move")
    for table in tables:
        op.execute(f"ALTER TABLE mrp.{table} NO FORCE ROW LEVEL SECURITY")
    op.execute("DELETE FROM mrp.booking WHERE order_kind <> 'customer_order'")
    # what was made and used counts as moved by hand; the figures of the lots stay
    op.execute(
        "UPDATE mrp.stock_move SET reason = 'manual' WHERE reason IN ('production', 'consumption')"
    )
    op.execute("UPDATE mrp.lot SET source = 'manual' WHERE source = 'production'")
    op.execute(
        "UPDATE mrp.role SET permissions = ARRAY(SELECT p FROM unnest(permissions) AS p "
        "WHERE split_part(p, ':', 1) <> 'manufacturing_orders')"
    )
    for table in tables:
        op.execute(f"ALTER TABLE mrp.{table} FORCE ROW LEVEL SECURITY")
    op.drop_column("booking", "order_kind", schema="mrp")
    _choices("lot", "source", SOURCES)
    _choices("stock_move", "reason", REASONS)
