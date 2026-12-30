"""The migrated database: health, privileges, and migrations that match the ORM."""

import importlib.util

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app.modules.identity.service import PRESET_ROLES
from app.modules.items.service import FIRST_UNITS
from tests.conftest import API_ROOT, alembic, request


async def test_ac_plat_01_database_available(migrated):
    [response] = await request(migrated.api, "/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": "test-sha",
        "database": "ok",
        "draining": False,
    }


def test_models_match_migrations(migrated):
    alembic(migrated.migrator, "check")


@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE mrp.extra (id int)",
        "ALTER TABLE mrp.job ADD COLUMN extra int",
        "DROP TABLE mrp.job",
        "TRUNCATE mrp.job",
        "UPDATE mrp.alembic_version SET version_num = 'x'",
    ],
)
async def test_app_role_cannot_change_the_structure(db, statement):
    async with db() as session:
        with pytest.raises(ProgrammingError, match="permission denied|must be owner"):
            await session.execute(text(statement))


def test_the_latest_migration_can_be_taken_back(migrated):
    alembic(migrated.migrator, "downgrade", "-1")
    alembic(migrated.migrator, "upgrade", "head")


async def test_ac_itm_14_companies_from_before_get_the_same(migrated, clean, admin_engine):
    alembic(migrated.migrator, "downgrade", "0005")
    async with admin_engine.begin() as conn:
        await conn.execute(text("INSERT INTO mrp.tenant (name) VALUES ('A'), ('B')"))
        await conn.execute(
            text(
                "INSERT INTO mrp.role (tenant_id, preset, name, permissions) "
                "SELECT t.id, r.preset, r.name, r.permissions FROM mrp.tenant t, (VALUES "
                "('sales', NULL, '{}'::text[]), "
                "('viewer', 'Guests', '{members:read,roles:read}'), "
                "(NULL, 'Own', '{members:read}')) AS r (preset, name, permissions)"
            )
        )
    alembic(migrated.migrator, "upgrade", "head")
    async with admin_engine.connect() as conn:

        async def rows(sql: str) -> list[tuple]:
            return [tuple(row) for row in (await conn.execute(text(sql))).all()]

        units = "SELECT string_agg(name, ',' ORDER BY name) FROM mrp.unit GROUP BY tenant_id"
        assert await rows(units) == [("kg,l,m2,pcs",)] * 2
        assert await rows("SELECT code, name FROM mrp.item_group") == [("GEN", "General")] * 2
        roles = await rows(
            "SELECT DISTINCT coalesce(preset, name), permissions, version FROM mrp.role ORDER BY 1"
        )
        assert roles == [
            ("Own", ["members:read"], 1),
            (
                "sales",
                [
                    "boms:read",
                    "customer_orders:create",
                    "customer_orders:delete",
                    "customer_orders:read",
                    "customer_orders:update",
                    "customers:create",
                    "customers:delete",
                    "customers:read",
                    "customers:update",
                    "feedback:create",
                    "feedback:delete",
                    "feedback:read",
                    "feedback:update",
                    "inquiries:create",
                    "inquiries:delete",
                    "inquiries:read",
                    "inquiries:update",
                    "items:read",
                    "manufacturing_orders:read",
                    "prices:read",
                    "prices:update",
                    "purchase_orders:read",
                    "quotations:create",
                    "quotations:delete",
                    "quotations:read",
                    "quotations:update",
                    "shipments:create",
                    "shipments:delete",
                    "shipments:read",
                    "shipments:update",
                    "stock:read",
                ],
                12,
            ),
            (
                "viewer",
                [
                    "boms:read",
                    "customer_orders:read",
                    "customers:read",
                    "feedback:read",
                    "inquiries:read",
                    "items:read",
                    "manufacturing_orders:read",
                    "members:read",
                    "purchase_orders:read",
                    "roles:read",
                    "routings:read",
                    "shipments:read",
                    "stock:read",
                    "vendors:read",
                    "work_centers:read",
                ],
                12,
            ),
        ]


async def test_ac_ven_20_companies_from_before_get_the_rights(migrated, clean, admin_engine):
    alembic(migrated.migrator, "downgrade", "0006")
    async with admin_engine.begin() as conn:
        await conn.execute(text("INSERT INTO mrp.tenant (name) VALUES ('A')"))
        await conn.execute(
            text(
                "INSERT INTO mrp.role (tenant_id, preset, permissions) "
                "SELECT id, 'purchasing', '{items:read}'::text[] FROM mrp.tenant"
            )
        )
    alembic(migrated.migrator, "upgrade", "head")
    async with admin_engine.connect() as conn:
        permissions = await conn.scalar(text("SELECT permissions FROM mrp.role"))
    assert {"vendors:create", "vendors:update", "costs:read", "costs:update"} < set(permissions)


def migration(name: str):
    spec = importlib.util.spec_from_file_location(name, API_ROOT / f"alembic/versions/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("name", "resources"),
    [
        ("0006_items", ("items", "prices", "settings")),
        ("0010_customers", ("customers",)),
        ("0011_inquiries", ("inquiries",)),
        ("0012_quotations", ("quotations",)),
        ("0015_inventory", ("stock",)),
        ("0016_customer_orders", ("customer_orders",)),
        ("0018_purchase_orders", ("purchase_orders",)),
        ("0021_manufacturing_orders", ("manufacturing_orders",)),
        ("0022_shipments", ("shipments",)),
        ("0023_feedback", ("feedback",)),
    ],
)
def test_ac_crm_21_ac_inq_12_ac_inq_29_ac_sal_34_ac_pur_28_old_companies(name, resources):
    """The migration has its own copy of what the code gives to a new company."""
    of_these = {
        preset: {p for p in permissions if p.split(":")[0] in resources}
        for preset, permissions in PRESET_ROLES.items()
    }
    given = {preset: set(added) for preset, added in migration(name).ADDED.items()}
    assert given == {preset: added for preset, added in of_these.items() if added}


def test_ac_mfd_30_rights_of_two_migrations():
    """`costs` came with vendors, and more of it with BOMs."""
    resources = ("vendors", "costs", "boms", "routings", "work_centers")
    given: dict[str, set[str]] = {}
    for name in ("0007_vendors", "0008_recipes"):
        for preset, added in migration(name).ADDED.items():
            given.setdefault(preset, set()).update(added)
    new = {
        preset: {p for p in permissions if p.split(":")[0] in resources}
        for preset, permissions in PRESET_ROLES.items()
        if preset != "administrator"
    }
    assert given == new


def test_new_and_existing_companies_have_the_same_units():
    assert migration("0006_items").UNITS == FIRST_UNITS
