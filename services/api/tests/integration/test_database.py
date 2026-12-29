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
            ("sales", ["items:read", "prices:read", "prices:update"], 2),
            ("viewer", ["items:read", "members:read", "roles:read"], 2),
        ]


async def test_new_and_existing_companies_have_the_same_rights(migrated):
    """The migration has its own copy of what the code gives to a new company."""
    path = API_ROOT / "alembic/versions/0006_items.py"
    spec = importlib.util.spec_from_file_location("migration_0006", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.UNITS == FIRST_UNITS
    new = {
        preset: {p for p in permissions if p.split(":")[0] in ("items", "prices", "settings")}
        for preset, permissions in PRESET_ROLES.items()
        if preset != "administrator"
    }
    assert {preset: set(added) for preset, added in migration.ADDED.items()} == new
