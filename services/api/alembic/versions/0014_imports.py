"""Tables that people import (FR-COM-15).

Only new tables.

Revision ID: 0014
Revises: 0013
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from app.core.tenant_tables import protect_table

revision: str = "0014"
down_revision: str | None = "0013"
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


def _text(name: str, *, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=nullable)


def upgrade() -> None:
    _company_table(
        "import_job",
        _text("kind"),
        _text("file_name"),
        _text("sheet", nullable=True),
        sa.Column("header", JSONB(), nullable=False),
        sa.Column("mapping", JSONB(), nullable=False),
        sa.Column("create_missing", sa.Boolean(), nullable=False),
        _text("phase"),
        sa.Column("groups", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("attempt", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "phase IN ('new', 'checking', 'checked', 'running', 'done')",
            name=op.f("ck_import_job_phase"),
        ),
    )
    _company_table(
        "import_row",
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("line", sa.Integer(), nullable=False),
        sa.Column("cells", JSONB(), nullable=False),
        sa.Column("place", sa.Integer(), nullable=False),
        _text("status", nullable=True),
        _text("planned", nullable=True),
        _text("record_code", nullable=True),
        _text("record_name", nullable=True),
        sa.Column("problems", JSONB(), nullable=False),
        sa.UniqueConstraint(
            "tenant_id", "job_id", "line", name="uq_import_row_tenant_id_job_id_line"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "job_id"],
            ["mrp.import_job.tenant_id", "mrp.import_job.id"],
            name="fk_import_row_tenant_id_job_id",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "status IN ('created', 'changed', 'unchanged', 'refused')",
            name=op.f("ck_import_row_status"),
        ),
    )
    op.create_index(
        "ix_import_job_created_at", "import_job", ["tenant_id", "created_at"], schema="mrp"
    )
    op.create_index(
        "ix_import_row_place", "import_row", ["tenant_id", "job_id", "place"], schema="mrp"
    )
    for table in ("import_job", "import_row"):
        for statement in protect_table(table):
            op.execute(statement)


def downgrade() -> None:
    op.drop_table("import_row", schema="mrp")
    op.drop_table("import_job", schema="mrp")
