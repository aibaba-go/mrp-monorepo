"""CI finds a table without protection (FR-PLAT-18)."""

import pytest
from sqlalchemy import text

from tools.check_tables import find_problems

RLS = "row-level security is not enabled and forced"
TENANT = "tenant_id uuid NOT NULL DEFAULT mrp.current_tenant_id() REFERENCES mrp.tenant"
KEY = "id uuid NOT NULL, PRIMARY KEY (tenant_id, id)"
OWN = "tenant_id = (SELECT mrp.current_tenant_id())"
PROTECT = (
    "ALTER TABLE mrp.bad ENABLE ROW LEVEL SECURITY, FORCE ROW LEVEL SECURITY;"
    f"CREATE POLICY company ON mrp.bad TO mrp_app USING ({OWN}) WITH CHECK ({OWN})"
)
GOOD = f"CREATE TABLE mrp.bad ({TENANT}, {KEY}); {PROTECT}"


async def problems_after(engine, sql: str) -> list[str]:
    """What the check finds when a migration contains `sql`; the change is taken back."""
    async with engine.connect() as conn:
        for statement in filter(None, sql.split(";")):
            await conn.execute(text(statement))
        found = await find_problems(conn)
        await conn.rollback()
    return found


async def test_every_table_of_the_product_is_protected(owner_engine, clean):
    assert await problems_after(owner_engine, "") == []


async def test_standard_tables_pass(owner_engine, demo):
    assert await problems_after(owner_engine, GOOD) == []


async def test_ac_plat_49_no_protection(owner_engine, clean):
    unprotected = f"CREATE TABLE mrp.bad ({TENANT}, {KEY})"
    assert await problems_after(owner_engine, unprotected) == [f"bad: {RLS}", "bad: no policy"]


async def test_ac_plat_50_no_company(owner_engine, clean):
    found = await problems_after(owner_engine, "CREATE TABLE mrp.bad (id int PRIMARY KEY)")
    assert found == ["bad: no tenant_id, and not listed as an exception"]


@pytest.mark.parametrize(
    ("columns", "problem"),
    [
        (
            f"{TENANT}, number text CONSTRAINT bad_number UNIQUE, {KEY}",
            "unique bad_number does not include tenant_id",
        ),
        (f"{TENANT}, id uuid PRIMARY KEY", "unique bad_pkey does not include tenant_id"),
        (
            f"{TENANT}, job_id uuid CONSTRAINT bad_job REFERENCES mrp.job, {KEY}",
            "reference bad_job does not include tenant_id",
        ),
    ],
)
async def test_ac_plat_51_key_or_reference_without_company(owner_engine, clean, columns, problem):
    found = await problems_after(owner_engine, f"CREATE TABLE mrp.bad ({columns}); {PROTECT}")
    assert found == [f"bad: {problem}"]


@pytest.mark.parametrize(
    ("sql", "problem"),
    [
        (
            f"{GOOD}; ALTER TABLE mrp.bad NO FORCE ROW LEVEL SECURITY",
            f"bad: {RLS}",
        ),
        # PostgreSQL combines policies with OR, so a second one opens the table (A-07)
        (
            f"{GOOD}; CREATE POLICY more ON mrp.bad USING (true)",
            "bad: policy more is not the standard one",
        ),
        (
            f"{GOOD}; ALTER TABLE mrp.bad ALTER tenant_id DROP DEFAULT",
            "bad: tenant_id does not default to the current company",
        ),
        (
            f"{GOOD}; ALTER TABLE mrp.bad DROP CONSTRAINT bad_tenant_id_fkey",
            "bad: tenant_id does not refer to a company",
        ),
        (
            f"{GOOD}; CREATE UNIQUE INDEX bad_index ON mrp.bad (id)",
            "bad: unique bad_index does not include tenant_id",
        ),
        (
            f"{GOOD}; GRANT SELECT ON mrp.bad TO mrp_dispatcher",
            "bad: mrp_dispatcher has rights on it",
        ),
        ("CREATE VIEW mrp.bad AS SELECT id FROM mrp.job", "bad: a view needs security_invoker"),
        (
            "CREATE MATERIALIZED VIEW mrp.bad AS SELECT id FROM mrp.job",
            "bad: materialized views and foreign tables have no row-level security",
        ),
        (
            "CREATE FUNCTION mrp.bad() RETURNS int LANGUAGE sql SECURITY DEFINER RETURN 1",
            "function bad: SECURITY DEFINER bypasses the isolation",
        ),
    ],
)
async def test_other_ways_around_the_isolation_are_found(owner_engine, clean, sql, problem):
    assert await problems_after(owner_engine, sql) == [problem]
