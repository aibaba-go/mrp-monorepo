"""Visits of platform operators in a customer's company (FR-ADM-08).

Only a new table: the previous version is not affected.

Revision ID: 0005
Revises: 0004
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _time(name: str, *, nullable: bool = False) -> sa.Column:
    default = None if nullable else sa.text("now()")
    return sa.Column(name, sa.DateTime(timezone=True), server_default=default, nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "support_visit",
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("operator_id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(), nullable=False),
        _time("created_at"),
        _time("last_seen_at"),
        _time("started_at", nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_support_visit"),
        sa.UniqueConstraint("token_hash", name="uq_support_visit_token_hash"),
        sa.ForeignKeyConstraint(
            ["operator_id"],
            ["mrp.operator.id"],
            name="fk_support_visit_operator_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["mrp.tenant.id"], name="fk_support_visit_tenant_id"
        ),
        schema="mrp",
    )
    op.create_index("ix_support_visit_operator_id", "support_visit", ["operator_id"], schema="mrp")
    # Sign-in data like the other sessions: only mrp_auth.
    op.execute("REVOKE ALL ON mrp.support_visit FROM mrp_app")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON mrp.support_visit TO mrp_auth")


def downgrade() -> None:
    op.drop_table("support_visit", schema="mrp")
