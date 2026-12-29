"""Customers, addresses, contacts and interactions (FR-CRM), and the rights of existing companies.

Only new tables, and permissions that the previous version ignores.

Revision ID: 0010
Revises: 0009
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.tenant_tables import protect_table

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# As in the code of this version; later changes there must not change this migration.
ALL = ["customers:create", "customers:delete", "customers:read", "customers:update"]
ADDED = {
    "manager": ALL,
    "sales": ALL,
    "engineering": ["customers:read"],
    "planning": ["customers:read"],
    "warehouse": ["customers:read"],
    "viewer": ["customers:read"],
}
TABLES = ("customer", "customer_address", "customer_contact", "interaction")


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


def _moment(name: str, *, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _version() -> sa.Column:
    return sa.Column("version", sa.Integer(), server_default="1", nullable=False)


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _of_customer(table: str, ondelete: str | None = None) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["tenant_id", "customer_id"],
        ["mrp.customer.tenant_id", "mrp.customer.id"],
        name=f"fk_{table}_tenant_id_customer_id",
        ondelete=ondelete,
    )


def upgrade() -> None:
    _company_table(
        "customer",
        _text("code"),
        _text("name"),
        _text("other_name", nullable=True),
        _text("status"),
        sa.Column("manager_id", sa.Uuid(), nullable=True),
        _text("country"),
        _text("tax_id", nullable=True),
        _text("branch_code", nullable=True),
        _text("phone", nullable=True),
        _text("email", nullable=True),
        _text("website", nullable=True),
        _text("currency"),
        _text("language"),
        sa.Column("discount", sa.Numeric(5, 2), nullable=True),
        sa.Column("payment_days", sa.Integer(), nullable=True),
        _text("payment_from"),
        sa.Column("next_contact_on", sa.Date(), nullable=True),
        _moment("last_contact_at"),
        _text("notes", nullable=True),
        _moment("deleted_at"),
        _version(),
        sa.UniqueConstraint("tenant_id", "code", name="uq_customer_tenant_id_code"),
        # Somebody who leaves the company does not take the customers along.
        sa.ForeignKeyConstraint(
            ["tenant_id", "manager_id"],
            ["mrp.membership.tenant_id", "mrp.membership.id"],
            name="fk_customer_tenant_id_manager_id",
            ondelete="SET NULL (manager_id)",
        ),
        _check(
            "customer",
            "status",
            "status IN ('no_contact', 'no_interest', 'interested', 'regular')",
        ),
        _check("customer", "language", "language IN ('th', 'en')"),
        _check("customer", "discount", "discount BETWEEN 0 AND 100"),
        _check("customer", "payment_days", "payment_days >= 0"),
        _check("customer", "payment_from", "payment_from IN ('invoice_date', 'end_of_month')"),
        _check("customer", "branch_code", "country = 'TH' OR branch_code IS NULL"),
    )
    _company_table(
        "customer_address",
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("place", sa.Integer(), nullable=False),
        _text("kind"),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        _text("recipient", nullable=True),
        _text("line1"),
        _text("line2", nullable=True),
        _text("district", nullable=True),
        _text("province", nullable=True),
        _text("postcode", nullable=True),
        _text("country"),
        _text("phone", nullable=True),
        _of_customer("customer_address", "CASCADE"),
        _check("customer_address", "kind", "kind IN ('billing', 'shipping', 'other')"),
    )
    _company_table(
        "customer_contact",
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("place", sa.Integer(), nullable=False),
        _text("name"),
        _text("job_title", nullable=True),
        _text("phone", nullable=True),
        _text("email", nullable=True),
        _of_customer("customer_contact", "CASCADE"),
    )
    _company_table(
        "interaction",
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        _text("kind"),
        _moment("happened_at", nullable=False),
        _text("contact_name", nullable=True),
        _text("author_kind"),
        _text("author_name", nullable=True),
        _text("text"),
        _version(),
        _of_customer("interaction"),
        _check("interaction", "kind", "kind IN ('call', 'visit', 'email', 'message', 'other')"),
    )
    for table, *columns in (
        ("customer", "manager_id"),
        ("customer", "next_contact_on"),
        ("customer_address", "customer_id"),
        ("customer_contact", "customer_id"),
        ("interaction", "customer_id", "happened_at"),
    ):
        op.create_index(f"ix_{table}_{columns[0]}", table, ["tenant_id", *columns], schema="mrp")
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
        "WHERE split_part(p, ':', 1) <> 'customers')"
    )
    op.execute("ALTER TABLE mrp.role FORCE ROW LEVEL SECURITY")
