"""Exchange rates (FR-CST-06). Only a new table.

Revision ID: 0009
Revises: 0008
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.tenant_tables import protect_table

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "exchange_rate",
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            server_default=sa.text("mrp.current_tenant_id()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("currency", sa.Text(), nullable=False),
        sa.Column("rate", sa.Numeric(18, 6), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_exchange_rate"),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["mrp.tenant.id"], name="fk_exchange_rate_tenant_id"
        ),
        sa.UniqueConstraint("tenant_id", "currency", name="uq_exchange_rate_tenant_id_currency"),
        sa.CheckConstraint("rate > 0", name=op.f("ck_exchange_rate_rate")),
        schema="mrp",
    )
    for statement in protect_table("exchange_rate"):
        op.execute(statement)


def downgrade() -> None:
    op.drop_table("exchange_rate", schema="mrp")
