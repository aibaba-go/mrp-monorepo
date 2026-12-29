"""Work centers, routings, BOMs and their versions (FR-MFD), and the rights of existing companies.

Only new tables, and permissions that the previous version ignores.

Revision ID: 0008
Revises: 0007
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.tenant_tables import protect_table

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# As in the code of this version; later changes there must not change this migration.
ALL = [
    f"{resource}:{action}"
    for resource in ("boms", "routings", "work_centers")
    for action in ("create", "delete", "read", "update")
]
ADDED = {
    "manager": ALL,
    "sales": ["boms:read"],
    "engineering": [*ALL, "costs:update"],
    "planning": [*ALL, "costs:update"],
    "purchasing": ["boms:read"],
    "warehouse": ["boms:read"],
    "viewer": ["boms:read", "routings:read", "work_centers:read"],
}
TABLES = (
    "work_center",
    "routing",
    "operation",
    "bom",
    "bom_line",
    "bom_routing",
    "recipe_version",
)
QUANTITY = sa.Numeric(18, 4)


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


def _version() -> sa.Column:
    return sa.Column("version", sa.Integer(), server_default="1", nullable=False)


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _unique(table: str, *columns: str) -> sa.UniqueConstraint:
    name = "_".join(("uq", table, "tenant_id", *columns))
    return sa.UniqueConstraint("tenant_id", *columns, name=name)


def _belongs_to(
    table: str, columns: list[str], target: str, theirs: list[str], ondelete: str | None = None
) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["tenant_id", *columns],
        [f"mrp.{target}.{column}" for column in ("tenant_id", *theirs)],
        name="_".join(("fk", table, "tenant_id", *columns)),
        ondelete=ondelete,
    )


def _recipe_table(name: str) -> None:
    _company_table(
        name,
        _column("code", sa.Text()),
        _column("name", sa.Text(), nullable=True),
        _column("item_id", sa.Uuid()),
        _column("notes", sa.Text(), nullable=True),
        _column("revision", sa.Integer()),
        _column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        _version(),
        _unique(name, "code"),
        _unique(name, "id", "item_id"),
        _belongs_to(name, ["item_id"], "item", ["id"]),
    )


def upgrade() -> None:
    _company_table(
        "work_center",
        _column("code", sa.Text()),
        _column("name", sa.Text()),
        _column("kind", sa.Text()),
        _column("hourly_rate", QUANTITY, nullable=True),
        _version(),
        _unique("work_center", "code"),
        _unique("work_center", "id", "kind"),
        _check("work_center", "kind", "kind IN ('work', 'wait')"),
        _check("work_center", "hourly_rate", "hourly_rate >= 0"),
        _check("work_center", "wait", "kind = 'work' OR hourly_rate IS NULL"),
    )
    _recipe_table("routing")
    _company_table(
        "operation",
        _column("routing_id", sa.Uuid()),
        _column("place", sa.Integer()),
        _column("work_center_id", sa.Uuid()),
        _column("kind", sa.Text()),
        _column("description", sa.Text()),
        _column("setup_minutes", QUANTITY),
        _column("cycle_minutes", QUANTITY),
        _column("capacity", QUANTITY),
        _column("fixed_cost", QUANTITY),
        _column("variable_cost", QUANTITY),
        _belongs_to("operation", ["routing_id"], "routing", ["id"], "CASCADE"),
        # with the kind: it cannot change while operations use the work center
        _belongs_to("operation", ["work_center_id", "kind"], "work_center", ["id", "kind"]),
        _check("operation", "minutes", "setup_minutes >= 0 AND cycle_minutes >= 0"),
        _check("operation", "capacity", "capacity > 0"),
        _check("operation", "costs", "fixed_cost >= 0 AND variable_cost >= 0"),
        _check(
            "operation",
            "wait",
            "kind = 'work' OR "
            "(setup_minutes = 0 AND capacity = 1 AND fixed_cost = 0 AND variable_cost = 0)",
        ),
    )
    _recipe_table("bom")
    _company_table(
        "bom_line",
        _column("bom_id", sa.Uuid()),
        _column("place", sa.Integer()),
        _column("item_id", sa.Uuid()),
        _column("unit_id", sa.Uuid()),
        _column("sub_unit", sa.Text(), nullable=True),
        _column("quantity", QUANTITY),
        _column("notes", sa.Text(), nullable=True),
        _belongs_to("bom_line", ["bom_id"], "bom", ["id"], "CASCADE"),
        # with the unit, and the conversion: neither can change while there is a quantity in it
        _belongs_to("bom_line", ["item_id", "unit_id"], "item", ["id", "unit_id"]),
        _belongs_to("bom_line", ["unit_id", "sub_unit"], "unit_conversion", ["unit_id", "name"]),
        _check("bom_line", "quantity", "quantity > 0"),
    )
    _company_table(
        "bom_routing",
        _column("bom_id", sa.Uuid()),
        _column("routing_id", sa.Uuid()),
        _column("item_id", sa.Uuid()),
        _unique("bom_routing", "bom_id", "routing_id"),
        _belongs_to("bom_routing", ["bom_id", "item_id"], "bom", ["id", "item_id"], "CASCADE"),
        _belongs_to("bom_routing", ["routing_id", "item_id"], "routing", ["id", "item_id"]),
    )
    _company_table(
        "recipe_version",
        _column("bom_id", sa.Uuid(), nullable=True),
        _column("routing_id", sa.Uuid(), nullable=True),
        _column("number", sa.Integer()),
        _column("content", postgresql.JSONB()),
        sa.Column(
            "at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        _column("actor_kind", sa.Text()),
        _column("actor_name", sa.Text(), nullable=True),
        _unique("recipe_version", "bom_id", "number"),
        _unique("recipe_version", "routing_id", "number"),
        _belongs_to("recipe_version", ["bom_id"], "bom", ["id"]),
        _belongs_to("recipe_version", ["routing_id"], "routing", ["id"]),
        _check("recipe_version", "one", "num_nonnulls(bom_id, routing_id) = 1"),
    )
    for table, column in (
        ("routing", "item_id"),
        ("operation", "routing_id"),
        ("operation", "work_center_id"),
        ("bom", "item_id"),
        ("bom_line", "bom_id"),
        ("bom_line", "item_id"),
        ("bom_routing", "routing_id"),
    ):
        op.create_index(f"ix_{table}_{column}", table, ["tenant_id", column], schema="mrp")
    for table in TABLES:
        for statement in protect_table(table):
            op.execute(statement)
    # Quotations and orders will refer to versions: they never change.
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON mrp.recipe_version FROM mrp_app")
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
        "WHERE split_part(p, ':', 1) NOT IN ('boms', 'routings', 'work_centers'))"
    )
    op.execute("ALTER TABLE mrp.role FORCE ROW LEVEL SECURITY")
