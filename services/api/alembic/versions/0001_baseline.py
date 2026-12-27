"""Baseline: privileges of the application role, and the job table (FR-PLAT-07).

Revision ID: 0001
Revises:
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # mrp_app reads and writes rows; only the migration role changes the structure. The default
    # privileges cover every later table that the same migration role creates.
    op.execute("GRANT USAGE ON SCHEMA mrp TO mrp_app")
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA mrp "
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO mrp_app"
    )
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA mrp GRANT USAGE ON SEQUENCES TO mrp_app")

    now = sa.text("now()")
    timestamp = sa.DateTime(timezone=True)
    op.create_table(
        "job",
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column(
            "payload", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.Column("status", sa.Text(), server_default="queued", nullable=False),
        sa.Column("run_at", timestamp, server_default=now, nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_retries", sa.Integer(), server_default="3", nullable=False),
        sa.Column("lease_token", sa.Uuid(), nullable=True),
        sa.Column("lease_until", timestamp, nullable=True),
        sa.Column("dedupe_key", sa.Text(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", timestamp, server_default=now, nullable=False),
        sa.Column("finished_at", timestamp, nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_job"),
        sa.UniqueConstraint("dedupe_key", name="uq_job_dedupe_key"),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'done', 'failed')", name=op.f("ck_job_status")
        ),
        sa.CheckConstraint(
            "(status = 'running') = (lease_token IS NOT NULL)", name=op.f("ck_job_lease_token")
        ),
        sa.CheckConstraint(
            "(status = 'running') = (lease_until IS NOT NULL)", name=op.f("ck_job_lease_until")
        ),
        sa.CheckConstraint("max_retries >= 0", name=op.f("ck_job_max_retries")),
        schema="mrp",
    )
    op.create_index(
        "ix_job_queued",
        "job",
        ["run_at", "id"],
        schema="mrp",
        postgresql_where=sa.text("status = 'queued'"),
    )
    op.create_index(
        "ix_job_running",
        "job",
        ["lease_until"],
        schema="mrp",
        postgresql_where=sa.text("status = 'running'"),
    )


def downgrade() -> None:
    op.drop_table("job", schema="mrp")
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA mrp "
        "REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM mrp_app"
    )
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA mrp REVOKE USAGE ON SEQUENCES FROM mrp_app")
    op.execute("REVOKE USAGE ON SCHEMA mrp FROM mrp_app")
