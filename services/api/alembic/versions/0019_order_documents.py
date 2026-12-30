"""What confirmed and placed orders say about both sides on paper (FR-DOC-07, 09, 10).

Only new columns that may be empty.

Revision ID: 0019
Revises: 0018
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("customer_order", "purchase_order")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column("document", JSONB(), nullable=True), schema="mrp")


def downgrade() -> None:
    for table in TABLES:
        op.drop_column(table, "document", schema="mrp")
