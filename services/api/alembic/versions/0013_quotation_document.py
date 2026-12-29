"""What documents say about the company (FR-SET-01), and what a sent quotation has said (FR-DOC-07).

Only a new table and new columns that may be empty.

Revision ID: 0013
Revises: 0012
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from app.core.tenant_tables import protect_table

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TEXTS = (
    "name_th",
    "name_en",
    "address_th",
    "address_en",
    "tax_id",
    "branch_code",
    "phone",
    "email",
    "website",
)


def upgrade() -> None:
    op.create_table(
        "company_logo",
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            server_default=sa.text("mrp.current_tenant_id()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("media_type", sa.Text(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_company_logo"),
        sa.ForeignKeyConstraint(["tenant_id"], ["mrp.tenant.id"], name="fk_company_logo_tenant_id"),
        schema="mrp",
    )
    for statement in protect_table("company_logo"):
        op.execute(statement)
    for name in TEXTS:
        op.add_column("company_settings", sa.Column(name, sa.Text(), nullable=True), schema="mrp")
    op.add_column("company_settings", sa.Column("logo_id", sa.Uuid(), nullable=True), schema="mrp")
    op.create_foreign_key(
        "fk_company_settings_tenant_id_logo_id",
        "company_settings",
        "company_logo",
        ["tenant_id", "logo_id"],
        ["tenant_id", "id"],
        source_schema="mrp",
        referent_schema="mrp",
    )
    op.add_column("quotation_version", sa.Column("document", JSONB(), nullable=True), schema="mrp")


def downgrade() -> None:
    op.drop_column("quotation_version", "document", schema="mrp")
    for name in ("logo_id", *TEXTS):
        op.drop_column("company_settings", name, schema="mrp")
    op.drop_table("company_logo", schema="mrp")
