"""Inquiries and their lines (FR-INQ), and the rights of existing companies.

Only new tables, and permissions that the previous version ignores.

Revision ID: 0011
Revises: 0010
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

from app.core.tenant_tables import protect_table

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# As in the code of this version; later changes there must not change this migration.
ALL = ["inquiries:create", "inquiries:delete", "inquiries:read", "inquiries:update"]
ADDED = {
    "manager": ALL,
    "sales": ALL,
    "engineering": ["inquiries:read", "inquiries:update"],
    "planning": ["inquiries:read"],
    "viewer": ["inquiries:read"],
}
TABLES = ("inquiry", "inquiry_line")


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


def upgrade() -> None:
    _company_table(
        "inquiry",
        _text("code"),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        _text("title"),
        _text("status"),
        _text("lost_reason", nullable=True),
        _text("contact_name", nullable=True),
        _text("customer_reference", nullable=True),
        sa.Column("received_on", sa.Date(), nullable=False),
        sa.Column("wanted_on", sa.Date(), nullable=True),
        sa.Column("manager_id", sa.Uuid(), nullable=True),
        _text("notes", nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.UniqueConstraint("tenant_id", "code", name="uq_inquiry_tenant_id_code"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["mrp.customer.tenant_id", "mrp.customer.id"],
            name="fk_inquiry_tenant_id_customer_id",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "manager_id"],
            ["mrp.membership.tenant_id", "mrp.membership.id"],
            name="fk_inquiry_tenant_id_manager_id",
            ondelete="SET NULL (manager_id)",
        ),
        sa.CheckConstraint(
            "status IN ('new', 'evaluating', 'quoted', 'won', 'lost')",
            name=op.f("ck_inquiry_status"),
        ),
        sa.CheckConstraint(
            "(status = 'lost') = (lost_reason IS NOT NULL)", name=op.f("ck_inquiry_lost_reason")
        ),
    )
    _company_table(
        "inquiry_line",
        sa.Column("inquiry_id", sa.Uuid(), nullable=False),
        sa.Column("place", sa.Integer(), nullable=False),
        _text("requirement"),
        sa.Column("item_id", sa.Uuid(), nullable=True),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("quantities", ARRAY(sa.Numeric(18, 4)), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "inquiry_id"],
            ["mrp.inquiry.tenant_id", "mrp.inquiry.id"],
            name="fk_inquiry_line_tenant_id_inquiry_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "unit_id"],
            ["mrp.unit.tenant_id", "mrp.unit.id"],
            name="fk_inquiry_line_tenant_id_unit_id",
        ),
        # The item keeps its unit as long as somebody has asked for so many of it.
        sa.ForeignKeyConstraint(
            ["tenant_id", "item_id", "unit_id"],
            ["mrp.item.tenant_id", "mrp.item.id", "mrp.item.unit_id"],
            name="fk_inquiry_line_tenant_id_item_id_unit_id",
        ),
        sa.CheckConstraint(
            "cardinality(quantities) BETWEEN 1 AND 5 AND 0 < ALL (quantities)",
            name=op.f("ck_inquiry_line_quantities"),
        ),
    )
    for table, column in (
        ("inquiry", "customer_id"),
        ("inquiry", "manager_id"),
        ("inquiry", "received_on"),
        ("inquiry_line", "inquiry_id"),
        ("inquiry_line", "item_id"),
        ("inquiry_line", "unit_id"),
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
        "WHERE split_part(p, ':', 1) <> 'inquiries')"
    )
    op.execute("ALTER TABLE mrp.role FORCE ROW LEVEL SECURITY")
