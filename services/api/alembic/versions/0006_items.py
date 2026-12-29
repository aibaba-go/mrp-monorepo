"""Items, groups and units, and the first ones for existing companies (FR-ITM).

Only new tables, and a column with a default. The previous version ignores the new permissions in
the preset roles.

Revision ID: 0006
Revises: 0005
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.tenant_tables import protect_table

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# As in the code of this version; later changes there must not change this migration.
UNITS = ("pcs", "kg", "l", "m2")
ALL = ["items:create", "items:delete", "items:read", "items:update"]
PRICES = ["prices:read", "prices:update"]
ADDED = {
    "manager": [*ALL, *PRICES, "settings:read"],
    "sales": ["items:read", *PRICES],
    "engineering": ALL,
    "planning": ALL,
    "purchasing": ["items:create", "items:read", "items:update"],
    "warehouse": ["items:read"],
    "viewer": ["items:read"],
}
TABLES = ("unit", "unit_conversion", "item_group", "item")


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


def _text(name: str, *, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=nullable)


def _id(name: str) -> sa.Column:
    return sa.Column(name, sa.Uuid(), nullable=False)


def _flag(name: str) -> sa.Column:
    return sa.Column(name, sa.Boolean(), nullable=False)


def _quantity(name: str) -> sa.Column:
    return sa.Column(name, sa.Numeric(18, 4), nullable=True)


def _version() -> sa.Column:
    return sa.Column("version", sa.Integer(), server_default="1", nullable=False)


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _belongs_to(
    table: str, column: str, target: str, ondelete: str | None = None
) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["tenant_id", column],
        [f"mrp.{target}.tenant_id", f"mrp.{target}.id"],
        name=f"fk_{table}_tenant_id_{column}",
        ondelete=ondelete,
    )


def upgrade() -> None:
    _company_table(
        "unit",
        _text("name"),
        _version(),
        sa.UniqueConstraint("tenant_id", "name", name="uq_unit_tenant_id_name"),
    )
    _company_table(
        "unit_conversion",
        _id("unit_id"),
        _text("name"),
        sa.Column("quantity", sa.Numeric(18, 8), nullable=False),
        _belongs_to("unit_conversion", "unit_id", "unit", ondelete="CASCADE"),
        sa.UniqueConstraint(
            "tenant_id", "unit_id", "name", name="uq_unit_conversion_tenant_id_unit_id_name"
        ),
        _check("unit_conversion", "quantity", "quantity > 0"),
    )
    _company_table(
        "item_group",
        _text("code"),
        _text("name"),
        _version(),
        sa.UniqueConstraint("tenant_id", "code", name="uq_item_group_tenant_id_code"),
    )
    _company_table(
        "item",
        _text("code"),
        _text("name"),
        _id("group_id"),
        _id("unit_id"),
        _text("source"),
        _text("state"),
        _flag("is_stocked"),
        _flag("is_sellable"),
        _quantity("selling_price"),
        _quantity("reorder_point"),
        _quantity("min_production_quantity"),
        _flag("separate_order"),
        _text("barcode", nullable=True),
        _text("notes", nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        _version(),
        _belongs_to("item", "group_id", "item_group"),
        _belongs_to("item", "unit_id", "unit"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_item_tenant_id_code"),
        _check("item", "source", "source IN ('made', 'purchased')"),
        _check("item", "state", "state IN ('draft', 'active')"),
        _check("item", "selling_price", "selling_price >= 0"),
        _check("item", "reorder_point", "reorder_point >= 0"),
        _check("item", "min_production_quantity", "min_production_quantity >= 0"),
        _check("item", "stocked", "is_stocked OR reorder_point IS NULL"),
        _check(
            "item",
            "made",
            "source = 'made' OR (min_production_quantity IS NULL AND NOT separate_order)",
        ),
    )
    op.create_index(
        "uq_item_tenant_id_barcode",
        "item",
        ["tenant_id", "barcode"],
        schema="mrp",
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index("ix_item_group_id", "item", ["tenant_id", "group_id"], schema="mrp")
    op.create_index("ix_item_unit_id", "item", ["tenant_id", "unit_id"], schema="mrp")

    # What the counter had reached with each earlier prefix (BR-GEN-006).
    op.add_column(
        "number_series",
        sa.Column("earlier", postgresql.JSONB(), server_default=sa.text("'{}'"), nullable=False),
        schema="mrp",
    )
    _fill_existing_companies()

    for table in TABLES:
        for statement in protect_table(table):
            op.execute(statement)
    # A new company starts with units and a group. mrp_auth creates it, and reads none of them.
    for table in ("unit", "item_group"):
        op.execute(f"GRANT INSERT ON mrp.{table} TO mrp_auth")
        op.execute(
            f"CREATE POLICY auth_access ON mrp.{table} FOR INSERT TO mrp_auth WITH CHECK (true)"
        )


def _fill_existing_companies() -> None:
    """The new tables are not protected yet; for the others this account must see all rows."""
    for table in ("tenant", "role"):
        op.execute(f"ALTER TABLE mrp.{table} NO FORCE ROW LEVEL SECURITY")
    db = op.get_bind()
    units = sa.text(
        "INSERT INTO mrp.unit (tenant_id, name) "
        "SELECT id, name.name FROM mrp.tenant, unnest(CAST(:units AS text[])) AS name (name)"
    )
    db.execute(units, {"units": list(UNITS)})
    op.execute(
        "INSERT INTO mrp.item_group (tenant_id, code, name) "
        "SELECT id, 'GEN', 'General' FROM mrp.tenant"
    )
    more = sa.text(
        "UPDATE mrp.role SET version = version + 1, permissions = "
        "ARRAY(SELECT DISTINCT unnest(permissions || CAST(:added AS text[])) ORDER BY 1) "
        "WHERE preset = :preset"
    )
    for preset, added in ADDED.items():
        db.execute(more, {"preset": preset, "added": added})
    for table in ("tenant", "role"):
        op.execute(f"ALTER TABLE mrp.{table} FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_column("number_series", "earlier", schema="mrp")
    for table in reversed(TABLES):
        op.drop_table(table, schema="mrp")
    op.execute("ALTER TABLE mrp.role NO FORCE ROW LEVEL SECURITY")
    op.execute(
        "UPDATE mrp.role SET permissions = ARRAY(SELECT p FROM unnest(permissions) AS p "
        "WHERE split_part(p, ':', 1) NOT IN ('items', 'prices', 'settings'))"
    )
    op.execute("ALTER TABLE mrp.role FORCE ROW LEVEL SECURITY")
