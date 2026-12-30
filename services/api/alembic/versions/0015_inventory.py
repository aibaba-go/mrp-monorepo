"""Locations, lots, write-offs and the stock ledger (FR-INV), and the rights of existing companies.

Only new tables, and permissions that the previous version ignores.

Revision ID: 0015
Revises: 0014
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.tenant_tables import protect_table

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# As in the code of this version; later changes there must not change this migration.
ALL = ["stock:create", "stock:delete", "stock:read", "stock:update"]
ADDED = {
    "manager": ALL,
    "warehouse": ALL,
    "planning": ["stock:read", "stock:update"],
    "sales": ["stock:read"],
    "engineering": ["stock:read"],
    "purchasing": ["stock:read"],
    "viewer": ["stock:read"],
}
TABLES = ("location", "lot", "write_off", "stock_move")
QUANTITY, UNIT_COST, VALUE = sa.Numeric(18, 4), sa.Numeric(18, 6), sa.Numeric(30, 2)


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


def _moment(name: str, *, nullable: bool = False) -> sa.Column:
    return _column(name, sa.DateTime(timezone=True), nullable=nullable)


def _version() -> sa.Column:
    return sa.Column("version", sa.Integer(), server_default="1", nullable=False)


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _part_of(table: str, column: str, other: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["tenant_id", column],
        [f"mrp.{other}.tenant_id", f"mrp.{other}.id"],
        name=f"fk_{table}_tenant_id_{column}",
    )


def _tables() -> None:
    _company_table(
        "location",
        _text("code"),
        _text("notes", nullable=True),
        _moment("deleted_at", nullable=True),
        _version(),
    )
    op.create_index(
        "uq_location_tenant_id_code",
        "location",
        ["tenant_id", "code"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
        schema="mrp",
    )
    _company_table(
        "lot",
        _text("code"),
        _column("item_id", sa.Uuid()),
        _column("unit_id", sa.Uuid()),
        _column("location_id", sa.Uuid()),
        _text("status"),
        _column("quantity", QUANTITY),
        _column("quantity_consumed", QUANTITY),
        _column("unit_cost", UNIT_COST),
        _column("remaining_value", VALUE),
        _text("source"),
        _column("split_from_id", sa.Uuid(), nullable=True),
        _moment("received_at"),
        _text("notes", nullable=True),
        _version(),
        sa.ForeignKeyConstraint(
            ["tenant_id", "item_id", "unit_id"],
            ["mrp.item.tenant_id", "mrp.item.id", "mrp.item.unit_id"],
            name="fk_lot_tenant_id_item_id_unit_id",
        ),
        _part_of("lot", "location_id", "location"),
        _part_of("lot", "split_from_id", "lot"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_lot_tenant_id_code"),
        _check("lot", "status", "status IN ('received', 'canceled')"),
        _check("lot", "source", "source IN ('manual', 'count')"),
        _check("lot", "quantity", "quantity >= 0"),
        _check("lot", "consumed", "quantity_consumed BETWEEN 0 AND quantity"),
        _check("lot", "unit_cost", "unit_cost >= 0"),
        _check(
            "lot",
            "remaining_value",
            "remaining_value >= 0 AND (remaining_value = 0 OR "
            "(quantity_consumed < quantity AND status <> 'canceled'))",
        ),
    )
    _company_table(
        "write_off",
        _text("code"),
        _column("lot_id", sa.Uuid()),
        _column("quantity", QUANTITY),
        _column("unit_cost", UNIT_COST),
        _column("value", VALUE),
        _text("kind"),
        _text("note", nullable=True),
        _text("status"),
        _moment("written_off_at"),
        _part_of("write_off", "lot_id", "lot"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_write_off_tenant_id_code"),
        _check(
            "write_off",
            "kind",
            "kind IN ('damaged', 'lost', 'sample', 'internal', 'count', 'other')",
        ),
        _check("write_off", "status", "status IN ('valid', 'canceled')"),
        _check("write_off", "quantity", "quantity > 0"),
    )
    _company_table(
        "stock_move",
        _column("lot_id", sa.Uuid()),
        _column("item_id", sa.Uuid()),
        _column("location_id", sa.Uuid()),
        _moment("moved_at"),
        _column("quantity", QUANTITY),
        _column("value", VALUE),
        _text("reason"),
        _text("document_kind", nullable=True),
        _column("document_id", sa.Uuid(), nullable=True),
        _text("actor_kind"),
        _text("actor_name", nullable=True),
        _part_of("stock_move", "lot_id", "lot"),
        _part_of("stock_move", "item_id", "item"),
        _part_of("stock_move", "location_id", "location"),
        _check(
            "stock_move",
            "reason",
            "reason IN ('manual', 'count', 'cancel', 'write_off', 'undo', 'relocation', "
            "'revaluation')",
        ),
        _check("stock_move", "document", "(document_kind IS NULL) = (document_id IS NULL)"),
    )


def upgrade() -> None:
    _tables()
    for table, *columns in (
        ("lot", "item_id", "received_at"),
        ("lot", "location_id"),
        ("lot", "split_from_id"),
        ("write_off", "lot_id"),
        ("stock_move", "lot_id"),
        ("stock_move", "item_id", "moved_at"),
        ("stock_move", "location_id"),
        ("stock_move", "moved_at"),
    ):
        op.create_index(f"ix_{table}_{columns[0]}", table, ["tenant_id", *columns], schema="mrp")
    _fill_existing_companies()
    for table in TABLES:
        for statement in protect_table(table):
            op.execute(statement)
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON mrp.stock_move FROM mrp_app")
    # A new company starts with a location. mrp_auth creates it, and reads none of them.
    op.execute("GRANT INSERT ON mrp.location TO mrp_auth")
    op.execute("CREATE POLICY auth_access ON mrp.location FOR INSERT TO mrp_auth WITH CHECK (true)")


def _fill_existing_companies() -> None:
    """The new tables are not protected yet; for the others this account must see all rows."""
    for table in ("tenant", "role"):
        op.execute(f"ALTER TABLE mrp.{table} NO FORCE ROW LEVEL SECURITY")
    op.execute("INSERT INTO mrp.location (tenant_id, code) SELECT id, 'MAIN' FROM mrp.tenant")
    more = sa.text(
        "UPDATE mrp.role SET version = version + 1, permissions = "
        "ARRAY(SELECT DISTINCT unnest(permissions || CAST(:added AS text[])) ORDER BY 1) "
        "WHERE preset = :preset"
    )
    for preset, added in ADDED.items():
        op.get_bind().execute(more, {"preset": preset, "added": added})
    for table in ("tenant", "role"):
        op.execute(f"ALTER TABLE mrp.{table} FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table, schema="mrp")
    op.execute("ALTER TABLE mrp.role NO FORCE ROW LEVEL SECURITY")
    op.execute(
        "UPDATE mrp.role SET permissions = ARRAY(SELECT p FROM unnest(permissions) AS p "
        "WHERE split_part(p, ':', 1) <> 'stock')"
    )
    op.execute("ALTER TABLE mrp.role FORCE ROW LEVEL SECURITY")
