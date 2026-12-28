"""Sign-in, members, roles and platform operators (FR-IAM, FR-ADM).

Only new tables, and a column with a default: the previous version is not affected.

mrp_auth holds the sign-in data. mrp_app, which runs all business code, sees of a person only
the name and email, and only of members of the current company.

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.tenant_tables import protect_table

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PRIVATE_TABLES = (
    "app_user",
    "user_session",
    "password_reset",
    "auth_attempt",
    "operator",
    "operator_session",
)
COMPANY_TABLES = ("role", "membership", "invitation")


def _id() -> sa.Column:
    return sa.Column("id", sa.Uuid(), server_default=sa.text("uuidv7()"), nullable=False)


def _time(name: str, *, default: bool = False, nullable: bool = False) -> sa.Column:
    server_default = sa.text("now()") if default else None
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=server_default, nullable=nullable
    )


def _tenant_id() -> sa.Column:
    return sa.Column(
        "tenant_id",
        sa.Uuid(),
        server_default=sa.text("mrp.current_tenant_id()"),
        nullable=False,
    )


def _tenant_key(table: str) -> tuple[sa.Constraint, sa.Constraint]:
    return (
        sa.PrimaryKeyConstraint("tenant_id", "id", name=f"pk_{table}"),
        sa.ForeignKeyConstraint(["tenant_id"], ["mrp.tenant.id"], name=f"fk_{table}_tenant_id"),
    )


def _role_key(table: str) -> sa.Constraint:
    return sa.ForeignKeyConstraint(
        ["tenant_id", "role_id"],
        ["mrp.role.tenant_id", "mrp.role.id"],
        name=f"fk_{table}_tenant_id_role_id",
    )


def _session_table(table: str, owner: str, owner_table: str) -> None:
    op.create_table(
        table,
        _id(),
        sa.Column(owner, sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(), nullable=False),
        _time("created_at", default=True),
        _time("last_seen_at", default=True),
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
        sa.UniqueConstraint("token_hash", name=f"uq_{table}_token_hash"),
        sa.ForeignKeyConstraint(
            [owner], [f"mrp.{owner_table}.id"], name=f"fk_{table}_{owner}", ondelete="CASCADE"
        ),
        schema="mrp",
    )
    op.create_index(f"ix_{table}_{owner}", table, [owner], schema="mrp")


def upgrade() -> None:
    op.add_column(
        "tenant",
        sa.Column("status", sa.Text(), server_default="active", nullable=False),
        schema="mrp",
    )
    op.create_check_constraint(
        op.f("ck_tenant_status"), "tenant", "status IN ('active', 'suspended')", schema="mrp"
    )

    op.create_table(
        "app_user",
        _id(),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("locale", sa.Text(), server_default="th", nullable=False),
        _time("created_at", default=True),
        sa.PrimaryKeyConstraint("id", name="pk_app_user"),
        sa.UniqueConstraint("email", name="uq_app_user_email"),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_app_user_email")),
        sa.CheckConstraint("locale IN ('th', 'en', 'zh')", name=op.f("ck_app_user_locale")),
        schema="mrp",
    )
    _session_table("user_session", "user_id", "app_user")
    op.create_table(
        "password_reset",
        _id(),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(), nullable=False),
        _time("expires_at"),
        sa.PrimaryKeyConstraint("id", name="pk_password_reset"),
        sa.UniqueConstraint("token_hash", name="uq_password_reset_token_hash"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["mrp.app_user.id"],
            name="fk_password_reset_user_id",
            ondelete="CASCADE",
        ),
        schema="mrp",
    )
    op.create_index("ix_password_reset_user_id", "password_reset", ["user_id"], schema="mrp")
    op.create_table(
        "auth_attempt",
        sa.Column("key_hash", sa.LargeBinary(), nullable=False),
        sa.Column("failed_at", sa.ARRAY(sa.DateTime(timezone=True)), nullable=False),
        sa.PrimaryKeyConstraint("key_hash", name="pk_auth_attempt"),
        schema="mrp",
    )
    op.create_table(
        "operator",
        _id(),
        sa.Column("username", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        _time("disabled_at", nullable=True),
        _time("created_at", default=True),
        sa.PrimaryKeyConstraint("id", name="pk_operator"),
        sa.UniqueConstraint("username", name="uq_operator_username"),
        sa.CheckConstraint("username = lower(username)", name=op.f("ck_operator_username")),
        schema="mrp",
    )
    _session_table("operator_session", "operator_id", "operator")

    op.create_table(
        "role",
        _tenant_id(),
        _id(),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("preset", sa.Text(), nullable=True),
        sa.Column(
            "is_administrator", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "permissions", sa.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False
        ),
        *_tenant_key("role"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_role_tenant_id_name"),
        sa.UniqueConstraint("tenant_id", "preset", name="uq_role_tenant_id_preset"),
        sa.CheckConstraint("name IS NOT NULL OR preset IS NOT NULL", name=op.f("ck_role_name")),
        schema="mrp",
    )
    op.create_index(
        "uq_role_administrator",
        "role",
        ["tenant_id"],
        schema="mrp",
        unique=True,
        postgresql_where=sa.text("is_administrator"),
    )
    op.create_table(
        "membership",
        _tenant_id(),
        _id(),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.Text(), server_default="active", nullable=False),
        _time("created_at", default=True),
        *_tenant_key("membership"),
        _role_key("membership"),
        sa.ForeignKeyConstraint(["user_id"], ["mrp.app_user.id"], name="fk_membership_user_id"),
        sa.UniqueConstraint("tenant_id", "user_id", name="uq_membership_tenant_id_user_id"),
        sa.CheckConstraint("status IN ('active', 'inactive')", name=op.f("ck_membership_status")),
        schema="mrp",
    )
    op.create_index("ix_membership_user_id", "membership", ["user_id"], schema="mrp")
    op.create_table(
        "invitation",
        _tenant_id(),
        _id(),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(), nullable=False),
        _time("expires_at"),
        _time("created_at", default=True),
        *_tenant_key("invitation"),
        _role_key("invitation"),
        sa.UniqueConstraint("tenant_id", "email", name="uq_invitation_tenant_id_email"),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_invitation_email")),
        schema="mrp",
    )
    op.create_index("ix_invitation_token_hash", "invitation", ["token_hash"], schema="mrp")

    # Sign-in data: only mrp_auth. The default privileges of 0001 gave them to mrp_app.
    op.execute("GRANT USAGE ON SCHEMA mrp TO mrp_auth")
    for table in PRIVATE_TABLES:
        op.execute(f"REVOKE ALL ON mrp.{table} FROM mrp_app")
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON mrp.{table} TO mrp_auth")

    for table in COMPANY_TABLES:
        for statement in protect_table(table):
            op.execute(statement)
    # A membership only comes into being by accepting an invitation, which mrp_auth handles.
    op.execute("REVOKE INSERT ON mrp.membership FROM mrp_app")

    # mrp_auth looks up companies before one is chosen, and creates them.
    op.execute("GRANT SELECT, INSERT, UPDATE (status) ON mrp.tenant TO mrp_auth")
    op.execute("GRANT SELECT, INSERT ON mrp.role, mrp.membership TO mrp_auth")
    # UPDATE of one column only makes it possible to lock the row while it is accepted
    op.execute("GRANT SELECT, INSERT, DELETE, UPDATE (expires_at) ON mrp.invitation TO mrp_auth")
    for table in ("tenant", *COMPANY_TABLES):
        op.execute(
            f"CREATE POLICY auth_access ON mrp.{table} TO mrp_auth USING (true) WITH CHECK (true)"
        )

    # Names of the members of the current company; the condition itself is limited to it.
    op.execute("GRANT SELECT (id, email, name) ON mrp.app_user TO mrp_app")
    op.execute("ALTER TABLE mrp.app_user ENABLE ROW LEVEL SECURITY, FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY auth_access ON mrp.app_user TO mrp_auth USING (true) WITH CHECK (true)"
    )
    op.execute(
        "CREATE POLICY members ON mrp.app_user FOR SELECT TO mrp_app USING (EXISTS ("
        "SELECT FROM mrp.membership m WHERE m.user_id = app_user.id "
        "AND m.tenant_id = (SELECT mrp.current_tenant_id())))"
    )


def downgrade() -> None:
    op.execute("DROP POLICY members ON mrp.app_user")
    for table in ("invitation", "membership", "role"):
        op.drop_table(table, schema="mrp")
    for table in ("operator_session", "operator", "auth_attempt", "password_reset"):
        op.drop_table(table, schema="mrp")
    op.drop_table("user_session", schema="mrp")
    op.drop_table("app_user", schema="mrp")
    op.execute("DROP POLICY auth_access ON mrp.tenant")
    op.execute("REVOKE ALL ON mrp.tenant FROM mrp_auth")
    op.execute("REVOKE USAGE ON SCHEMA mrp FROM mrp_auth")
    op.drop_constraint(op.f("ck_tenant_status"), "tenant", schema="mrp")
    op.drop_column("tenant", "status", schema="mrp")
