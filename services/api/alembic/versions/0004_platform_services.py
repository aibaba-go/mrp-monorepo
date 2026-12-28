"""Action log, submissions and events done once, number series, versions (FR-IAM-14, FR-COM-11,
FR-PLAT-21, 22, FR-SET-04).

Only new tables, and a column with a default: the previous version is not affected.

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.tenant_tables import protect_table

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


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
    for statement in protect_table(name):
        op.execute(statement)


def _text(name: str, *, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=nullable)


def _now(name: str) -> sa.Column:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    _company_table(
        "action_log",
        _now("at"),
        _text("actor_kind"),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        _text("actor_name", nullable=True),
        _text("action"),
        _text("record_kind"),
        sa.Column("record_id", sa.Uuid(), nullable=False),
        _text("record_name"),
        sa.Column("changes", postgresql.JSONB(), nullable=True),
        _text("ip", nullable=True),
        _text("request_id", nullable=True),
    )
    for name, columns in {
        "newest": ["tenant_id", "id"],
        "record": ["tenant_id", "record_kind", "record_id", "id"],
        "actor": ["tenant_id", "actor_id", "id"],
    }.items():
        op.create_index(f"ix_action_log_{name}", "action_log", columns, schema="mrp")
    # Entries stay as they are (AC-IAM-63). mrp_auth adds some, e.g. for signing in.
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON mrp.action_log FROM mrp_app")
    op.execute("GRANT INSERT ON mrp.action_log TO mrp_auth")
    op.execute(
        "CREATE POLICY auth_access ON mrp.action_log FOR INSERT TO mrp_auth WITH CHECK (true)"
    )

    _company_table(
        "done_once",
        _text("scope"),
        sa.Column("key", sa.Uuid(), nullable=False),
        sa.Column("content_hash", sa.LargeBinary(), nullable=True),
        sa.Column("record_id", sa.Uuid(), nullable=True),
        _now("created_at"),
        sa.UniqueConstraint("tenant_id", "scope", "key", name="uq_done_once_tenant_id_scope_key"),
    )
    op.create_index(
        "ix_done_once_age", "done_once", ["tenant_id", "scope", "created_at"], schema="mrp"
    )

    _company_table(
        "number_series",
        _text("kind"),
        _text("prefix"),
        sa.Column("width", sa.Integer(), server_default="5", nullable=False),
        sa.Column("next_number", sa.BigInteger(), server_default="1", nullable=False),
        sa.UniqueConstraint("tenant_id", "kind", name="uq_number_series_tenant_id_kind"),
        sa.CheckConstraint("char_length(prefix) <= 10", name=op.f("ck_number_series_prefix")),
        sa.CheckConstraint("width BETWEEN 1 AND 12", name=op.f("ck_number_series_width")),
        sa.CheckConstraint("next_number > 0", name=op.f("ck_number_series_next_number")),
    )

    op.add_column(
        "role", sa.Column("version", sa.Integer(), server_default="1", nullable=False), schema="mrp"
    )


def downgrade() -> None:
    op.drop_column("role", "version", schema="mrp")
    for table in ("number_series", "done_once", "action_log"):
        op.drop_table(table, schema="mrp")
