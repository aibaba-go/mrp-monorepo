"""The migrated database: health, privileges, and migrations that match the ORM."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from tests.conftest import alembic, request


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
