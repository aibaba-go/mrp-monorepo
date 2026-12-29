"""Quotations in versions (FR-INQ-08), settings of a company, and the rights of existing companies.

Only new tables, and permissions that the previous version ignores.

Revision ID: 0012
Revises: 0011
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.tenant_tables import protect_table

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# As in the code of this version; later changes there must not change this migration.
ALL = ["quotations:create", "quotations:delete", "quotations:read", "quotations:update"]
ADDED = {"manager": ALL, "sales": ALL}
TABLES = (
    "company_settings",
    "quotation",
    "quotation_version",
    "quotation_line",
    "quotation_price",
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


def _text(name: str, *, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=nullable)


def _id(name: str, *, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.Uuid(), nullable=nullable)


def _number(name: str, digits: int, decimals: int, *, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.Numeric(digits, decimals), nullable=nullable)


def _version() -> sa.Column:
    return sa.Column("version", sa.Integer(), server_default="1", nullable=False)


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _to(table: str, *columns: str, of: str, ondelete: str | None = None, **more: str):
    """`more`: a column that has another name there."""
    return sa.ForeignKeyConstraint(
        ["tenant_id", *columns],
        [f"mrp.{of}.tenant_id", *(f"mrp.{of}.{more.get(c, c)}" for c in columns)],
        name=f"fk_{table}_tenant_id_{'_'.join(columns)}",
        ondelete=ondelete,
    )


def upgrade() -> None:
    _company_table(
        "company_settings",
        _number("tax_rate", 5, 2),
        sa.Column("quotation_days", sa.Integer(), nullable=False),
        _version(),
        sa.UniqueConstraint("tenant_id", name="uq_company_settings_tenant_id"),
        _check("company_settings", "tax_rate", "tax_rate BETWEEN 0 AND 100"),
        _check("company_settings", "quotation_days", "quotation_days BETWEEN 1 AND 365"),
    )
    _company_table(
        "quotation",
        _text("code"),
        _id("customer_id"),
        _id("inquiry_id", nullable=True),
        _text("title"),
        _id("manager_id", nullable=True),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        _version(),
        sa.UniqueConstraint("tenant_id", "code", name="uq_quotation_tenant_id_code"),
        _to("quotation", "customer_id", of="customer", customer_id="id"),
        _to("quotation", "inquiry_id", of="inquiry", inquiry_id="id"),
        _to(
            "quotation",
            "manager_id",
            of="membership",
            ondelete="SET NULL (manager_id)",
            manager_id="id",
        ),
    )
    _company_table(
        "quotation_version",
        _id("quotation_id"),
        sa.Column("number", sa.Integer(), nullable=False),
        _text("status"),
        _text("currency"),
        _text("language"),
        _number("tax_rate", 5, 2),
        _number("discount", 5, 2),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("payment_days", sa.Integer(), nullable=True),
        _text("payment_from"),
        _text("contact_name", nullable=True),
        _text("delivery", nullable=True),
        _text("notes", nullable=True),
        _text("reject_reason", nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        _number("exchange_rate", 18, 6, nullable=True),
        sa.Column("gross", sa.Numeric(), nullable=True),
        sa.UniqueConstraint(
            "tenant_id",
            "quotation_id",
            "number",
            name="uq_quotation_version_tenant_id_quotation_id_number",
        ),
        _to("quotation_version", "quotation_id", of="quotation", quotation_id="id"),
        _check(
            "quotation_version",
            "status",
            "status IN ('draft', 'sent', 'accepted', 'rejected', 'replaced')",
        ),
        _check(
            "quotation_version",
            "reject_reason",
            "(status = 'rejected') = (reject_reason IS NOT NULL)",
        ),
        _check("quotation_version", "language", "language IN ('th', 'en')"),
        _check("quotation_version", "tax_rate", "tax_rate BETWEEN 0 AND 100"),
        _check("quotation_version", "discount", "discount BETWEEN 0 AND 100"),
        _check("quotation_version", "payment_days", "payment_days >= 0"),
        _check(
            "quotation_version",
            "payment_from",
            "payment_from IN ('invoice_date', 'end_of_month')",
        ),
    )
    _company_table(
        "quotation_line",
        _id("version_id"),
        sa.Column("place", sa.Integer(), nullable=False),
        _text("description"),
        _id("item_id", nullable=True),
        _id("unit_id"),
        _number("discount", 5, 2),
        _id("bom_id", nullable=True),
        sa.Column("bom_revision", sa.Integer(), nullable=True),
        _to(
            "quotation_line",
            "version_id",
            of="quotation_version",
            ondelete="CASCADE",
            version_id="id",
        ),
        _to("quotation_line", "unit_id", of="unit", unit_id="id"),
        # The item keeps its unit as long as somebody has a price for so many of it.
        _to("quotation_line", "item_id", "unit_id", of="item", item_id="id"),
        _to("quotation_line", "bom_id", of="bom", bom_id="id"),
        _check("quotation_line", "discount", "discount BETWEEN 0 AND 100"),
    )
    _company_table(
        "quotation_price",
        _id("line_id"),
        sa.Column("place", sa.Integer(), nullable=False),
        _number("quantity", 18, 4),
        _number("price", 18, 4, nullable=True),
        sa.Column("chosen", sa.Boolean(), nullable=False),
        sa.Column("unit_cost", sa.Numeric(), nullable=True),
        sa.Column("cost_complete", sa.Boolean(), nullable=True),
        sa.Column("without_routing", sa.Boolean(), nullable=True),
        _to("quotation_price", "line_id", of="quotation_line", ondelete="CASCADE", line_id="id"),
        _check("quotation_price", "quantity", "quantity > 0"),
        _check("quotation_price", "price", "price >= 0"),
    )
    for table, column in (
        ("quotation", "customer_id"),
        ("quotation", "inquiry_id"),
        ("quotation", "manager_id"),
        ("quotation_line", "version_id"),
        ("quotation_line", "item_id"),
        ("quotation_line", "unit_id"),
        ("quotation_price", "line_id"),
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
    op.execute("ALTER TABLE mrp.role NO FORCE ROW LEVEL SECURITY")
    op.execute(
        "UPDATE mrp.role SET permissions = ARRAY(SELECT p FROM unnest(permissions) AS p "
        "WHERE split_part(p, ':', 1) <> 'quotations')"
    )
    op.execute("ALTER TABLE mrp.role FORCE ROW LEVEL SECURITY")
