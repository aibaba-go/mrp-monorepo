"""Feedback of customers and closed orders (FR-FBK), and the rights of existing companies.

A new table, and a column that may be empty: for the previous version a closed order is one that
was shipped.

Revision ID: 0023
Revises: 0022
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.tenant_tables import protect_table

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# As in the code of this version; later changes there must not change this migration.
READ = ["feedback:read"]
ALL = [f"feedback:{action}" for action in ("create", "delete", "read", "update")]
ADDED = {
    "manager": ALL,
    "sales": ALL,
    "warehouse": ["feedback:create", "feedback:read", "feedback:update"],
    "engineering": ["feedback:read", "feedback:update"],
    "planning": ["feedback:read", "feedback:update"],
    "purchasing": READ,
    "viewer": READ,
}
TABLE = "feedback"
OTHERS = {
    "order_id": "customer_order",
    "shipment_id": "shipment",
    "shipment_line_id": "shipment_line",
    "replacement_id": "customer_order",
    "manufacturing_order_id": "manufacturing_order",
    "bom_id": "bom",
    "manager_id": "membership",
}


def _uuid(name: str) -> sa.Column:
    return sa.Column(name, sa.Uuid(), nullable=name != "order_id")


def _text(name: str, *, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=nullable)


def _check(name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{TABLE}_{name}"))


def _of(column: str, other: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["tenant_id", column],
        [f"mrp.{other}.tenant_id", f"mrp.{other}.id"],
        name=f"fk_{TABLE}_tenant_id_{column}",
        ondelete="SET NULL (manager_id)" if column == "manager_id" else None,
    )


def upgrade() -> None:
    op.add_column(
        "customer_order",
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        schema="mrp",
    )
    op.create_check_constraint(
        op.f("ck_customer_order_closed"),
        "customer_order",
        "closed_at IS NULL OR is_shipped",
        schema="mrp",
    )
    op.create_table(
        TABLE,
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            server_default=sa.text("mrp.current_tenant_id()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        _text("code"),
        *(_uuid(name) for name in OTHERS),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=True),
        _text("kind"),
        _text("text"),
        sa.Column("reported_on", sa.Date(), nullable=False),
        _text("status"),
        _text("solution", nullable=True),
        _text("result", nullable=True),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "id", name=f"pk_{TABLE}"),
        sa.ForeignKeyConstraint(["tenant_id"], ["mrp.tenant.id"], name=f"fk_{TABLE}_tenant_id"),
        sa.UniqueConstraint("tenant_id", "code", name=f"uq_{TABLE}_tenant_id_code"),
        *(_of(column, other) for column, other in OTHERS.items()),
        _check("kind", "kind IN ('quality', 'quantity', 'delivery', 'packaging', 'other')"),
        _check("status", "status IN ('open', 'in_progress', 'done')"),
        _check("solution", "solution IN ('nothing', 'replacement', 'rework', 'bom_change')"),
        _check(
            "done",
            "(status = 'done') = (done_at IS NOT NULL) AND "
            "(status <> 'done' OR (solution IS NOT NULL AND result IS NOT NULL))",
        ),
        _check("line", "shipment_line_id IS NULL OR shipment_id IS NOT NULL"),
        _check("quantity", "quantity IS NULL OR (quantity > 0 AND shipment_line_id IS NOT NULL)"),
        schema="mrp",
    )
    for column in OTHERS:
        op.create_index(f"ix_{TABLE}_{column}", TABLE, ["tenant_id", column], schema="mrp")
    for statement in protect_table(TABLE):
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
    op.drop_table(TABLE, schema="mrp")
    op.drop_constraint(op.f("ck_customer_order_closed"), "customer_order", schema="mrp")
    op.drop_column("customer_order", "closed_at", schema="mrp")
    op.execute("ALTER TABLE mrp.role NO FORCE ROW LEVEL SECURITY")
    op.execute(
        "UPDATE mrp.role SET permissions = ARRAY(SELECT p FROM unnest(permissions) AS p "
        "WHERE split_part(p, ':', 1) <> 'feedback')"
    )
    op.execute("ALTER TABLE mrp.role FORCE ROW LEVEL SECURITY")
