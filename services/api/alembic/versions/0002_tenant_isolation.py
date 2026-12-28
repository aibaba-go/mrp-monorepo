"""Isolation of companies: the company table, and jobs that belong to a company (FR-PLAT-12, 16).

The previous version keeps running during the deploy: the new column is nullable, and mrp_app
keeps its rights on `job`. Its worker no longer sees jobs, but no job kinds existed yet.

Revision ID: 0002
Revises: 0001
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.tenant_tables import protect_table

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # NULL without a company; after a transaction the setting is '' and not NULL
    op.execute(
        "CREATE FUNCTION mrp.current_tenant_id() RETURNS uuid LANGUAGE sql STABLE "
        "RETURN nullif(current_setting('app.tenant_id', true), '')::uuid"
    )

    op.create_table(
        "tenant",
        sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_tenant"),
        schema="mrp",
    )
    op.execute("REVOKE INSERT, UPDATE, DELETE ON mrp.tenant FROM mrp_app")
    for statement in protect_table("tenant", column="id"):
        op.execute(statement)

    op.add_column(
        "job",
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("mrp.tenant.id", name="fk_job_tenant_id"),
            server_default=sa.text("mrp.current_tenant_id()"),
            nullable=True,
        ),
        schema="mrp",
    )
    op.drop_constraint("uq_job_dedupe_key", "job", schema="mrp")
    # platform jobs have no company; without the condition, NULLS NOT DISTINCT would also allow
    # only one job without a key
    op.create_index(
        "uq_job_tenant_id_dedupe_key",
        "job",
        ["tenant_id", "dedupe_key"],
        schema="mrp",
        unique=True,
        postgresql_nulls_not_distinct=True,
        postgresql_where=sa.text("dedupe_key IS NOT NULL"),
    )
    for statement in protect_table("job"):
        op.execute(statement)

    # The dispatcher takes jobs of all companies and creates those of the platform. It cannot
    # change the company, kind or arguments of a job, nor read any other table.
    op.execute("GRANT USAGE ON SCHEMA mrp TO mrp_dispatcher")
    op.execute("GRANT SELECT, INSERT ON mrp.job TO mrp_dispatcher")
    op.execute(
        "GRANT UPDATE (status, run_at, attempts, lease_token, lease_until, last_error, finished_at)"
        " ON mrp.job TO mrp_dispatcher"
    )
    op.execute("CREATE POLICY dispatcher_read ON mrp.job FOR SELECT TO mrp_dispatcher USING (true)")
    op.execute(
        "CREATE POLICY dispatcher_update ON mrp.job FOR UPDATE TO mrp_dispatcher USING (true)"
    )
    op.execute(
        "CREATE POLICY dispatcher_insert ON mrp.job FOR INSERT TO mrp_dispatcher "
        "WITH CHECK (tenant_id IS NULL)"
    )


def downgrade() -> None:
    for policy in ("dispatcher_insert", "dispatcher_update", "dispatcher_read", "company"):
        op.execute(f"DROP POLICY {policy} ON mrp.job")
    op.execute("ALTER TABLE mrp.job DISABLE ROW LEVEL SECURITY, NO FORCE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON mrp.job FROM mrp_dispatcher")
    op.execute("REVOKE USAGE ON SCHEMA mrp FROM mrp_dispatcher")
    op.drop_index("uq_job_tenant_id_dedupe_key", "job", schema="mrp")
    op.create_unique_constraint("uq_job_dedupe_key", "job", ["dedupe_key"], schema="mrp")
    op.drop_column("job", "tenant_id", schema="mrp")
    op.drop_table("tenant", schema="mrp")
    op.execute("DROP FUNCTION mrp.current_tenant_id()")
