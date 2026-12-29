"""Vendors and purchase terms (FR-VEN, FR-ITM-07), and the rights of existing companies.

Only new tables, a unique constraint on `item`, and permissions that the previous version ignores.

Revision ID: 0007
Revises: 0006
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.tenant_tables import protect_table

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# As in the code of this version; later changes there must not change this migration.
ALL = ["vendors:create", "vendors:delete", "vendors:read", "vendors:update"]
COSTS = ["costs:read", "costs:update"]
ADDED = {
    "manager": [*ALL, *COSTS],
    "engineering": ["costs:read", "vendors:read"],
    "planning": ["costs:read", "vendors:read"],
    "purchasing": [*ALL, *COSTS],
    "warehouse": ["vendors:read"],
    "viewer": ["vendors:read"],
}
TABLES = ("vendor", "vendor_contact", "purchase_term")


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


def _number(name: str, kind: sa.types.TypeEngine, *, nullable: bool = False) -> sa.Column:
    return sa.Column(name, kind, nullable=nullable)


def _version() -> sa.Column:
    return sa.Column("version", sa.Integer(), server_default="1", nullable=False)


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_item_tenant_id_id_unit_id", "item", ["tenant_id", "id", "unit_id"], schema="mrp"
    )
    _company_table(
        "vendor",
        _text("code"),
        _text("name"),
        _text("other_name", nullable=True),
        _text("tax_id", nullable=True),
        _text("branch_code", nullable=True),
        _text("phone", nullable=True),
        _text("email", nullable=True),
        _text("website", nullable=True),
        _text("address_line1", nullable=True),
        _text("address_line2", nullable=True),
        _text("district", nullable=True),
        _text("province", nullable=True),
        _text("postcode", nullable=True),
        _text("country"),
        _text("currency"),
        _number("lead_time_days", sa.Integer(), nullable=True),
        _number("payment_days", sa.Integer(), nullable=True),
        _text("payment_from"),
        _text("notes", nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        _version(),
        sa.UniqueConstraint("tenant_id", "code", name="uq_vendor_tenant_id_code"),
        sa.UniqueConstraint("tenant_id", "id", "currency", name="uq_vendor_tenant_id_id_currency"),
        _check("vendor", "lead_time_days", "lead_time_days >= 0"),
        _check("vendor", "payment_days", "payment_days >= 0"),
        _check("vendor", "payment_from", "payment_from IN ('invoice_date', 'end_of_month')"),
        _check("vendor", "branch_code", "country = 'TH' OR branch_code IS NULL"),
    )
    _company_table(
        "vendor_contact",
        sa.Column("vendor_id", sa.Uuid(), nullable=False),
        _number("place", sa.Integer()),
        _text("name"),
        _text("job_title", nullable=True),
        _text("phone", nullable=True),
        _text("email", nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_id", "vendor_id"],
            ["mrp.vendor.tenant_id", "mrp.vendor.id"],
            name="fk_vendor_contact_tenant_id_vendor_id",
            ondelete="CASCADE",
        ),
    )
    _company_table(
        "purchase_term",
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("vendor_id", sa.Uuid(), nullable=False),
        _text("currency"),
        _number("priority", sa.Integer()),
        _text("vendor_part_no", nullable=True),
        _number("price", sa.Numeric(18, 4)),
        _number("lead_time_days", sa.Integer(), nullable=True),
        _number("min_quantity", sa.Numeric(18, 4)),
        _text("vendor_unit", nullable=True),
        _number("conversion", sa.Numeric(18, 8)),
        sa.Column("whole_units_only", sa.Boolean(), nullable=False),
        _version(),
        # With the unit and the currency: neither can change while there is a price for it.
        sa.ForeignKeyConstraint(
            ["tenant_id", "item_id", "unit_id"],
            ["mrp.item.tenant_id", "mrp.item.id", "mrp.item.unit_id"],
            name="fk_purchase_term_tenant_id_item_id_unit_id",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "vendor_id", "currency"],
            ["mrp.vendor.tenant_id", "mrp.vendor.id", "mrp.vendor.currency"],
            name="fk_purchase_term_tenant_id_vendor_id_currency",
        ),
        _check("purchase_term", "price", "price >= 0"),
        _check("purchase_term", "lead_time_days", "lead_time_days >= 0"),
        _check("purchase_term", "min_quantity", "min_quantity >= 0"),
        _check("purchase_term", "conversion", "conversion > 0"),
        _check(
            "purchase_term",
            "vendor_unit",
            "vendor_unit IS NOT NULL OR (conversion = 1 AND NOT whole_units_only)",
        ),
    )
    for table, column in (
        ("vendor_contact", "vendor_id"),
        ("purchase_term", "item_id"),
        ("purchase_term", "vendor_id"),
    ):
        op.create_index(f"ix_{table}_{column}", table, ["tenant_id", column], schema="mrp")
    for table in TABLES:
        for statement in protect_table(table):
            op.execute(statement)
    _give_rights()


def _give_rights() -> None:
    more = sa.text(
        "UPDATE mrp.role SET version = version + 1, permissions = "
        "ARRAY(SELECT DISTINCT unnest(permissions || CAST(:added AS text[])) ORDER BY 1) "
        "WHERE preset = :preset"
    )
    # This account must see the rows of all companies.
    op.execute("ALTER TABLE mrp.role NO FORCE ROW LEVEL SECURITY")
    for preset, added in ADDED.items():
        op.get_bind().execute(more, {"preset": preset, "added": added})
    op.execute("ALTER TABLE mrp.role FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table, schema="mrp")
    op.drop_constraint("uq_item_tenant_id_id_unit_id", "item", schema="mrp")
    op.execute("ALTER TABLE mrp.role NO FORCE ROW LEVEL SECURITY")
    op.execute(
        "UPDATE mrp.role SET permissions = ARRAY(SELECT p FROM unnest(permissions) AS p "
        "WHERE split_part(p, ':', 1) NOT IN ('vendors', 'costs'))"
    )
    op.execute("ALTER TABLE mrp.role FORCE ROW LEVEL SECURITY")
