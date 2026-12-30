"""Every table keeps the companies apart (FR-PLAT-18). Reads the structure of a migrated
database; run by tests/integration/test_table_protection.py, and so by CI."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

# Tables that do not follow the rules for business tables, and why.
EXCEPTIONS = {
    "alembic_version": "version of the schema; the backend cannot write it",
    "tenant": "the companies themselves; mrp_app reads only the row of the current company",
    "job": "also holds jobs of the platform, without a company; policies tested in test_isolation",
}
# Sign-in data: the account that runs business code must not read it.
PRIVATE = (
    "user_session",
    "password_reset",
    "auth_attempt",
    "operator",
    "operator_session",
    "support_visit",
)
EXCEPTIONS |= dict.fromkeys(PRIVATE, "sign-in data without a company; only mrp_auth has rights")
EXCEPTIONS["app_user"] = "people in several companies; mrp_app sees names of its own members only"
# It creates companies: in the last four before `stock_check` it may add rows, but not read them; of
# that one it reads how many differences there are.
COMPANY_TABLES_OF_AUTH = {
    "role",
    "membership",
    "invitation",
    "action_log",
    "unit",
    "item_group",
    "location",
    "stock_check",
}
# Everything else is refused for these two accounts, so a new business table is safe from them.
ACCOUNT_TABLES = {
    "mrp_dispatcher": {"job", "tenant"},  # of a company: whether it is active, not its name
    "mrp_auth": {*PRIVATE, "app_user", "tenant", *COMPANY_TABLES_OF_AUTH},
}

_OWN_ROWS = "(tenant_id = ( SELECT mrp.current_tenant_id() AS current_tenant_id))"

_RELATIONS = """
SELECT c.oid, c.relname AS name, c.relkind::text AS kind,
  c.relrowsecurity AS enabled, c.relforcerowsecurity AS forced,
  coalesce(c.reloptions, '{}') && ARRAY['security_invoker=true', 'security_invoker=on',
    'security_invoker=1'] AS invoker,
  a.attnum AS tenant_column, coalesce(a.attnotnull, false) AS required,
  pg_get_expr(d.adbin, d.adrelid) AS default_value,
  ARRAY(
    SELECT role FROM unnest(ARRAY['mrp_app', 'mrp_dispatcher', 'mrp_auth']) AS role
    WHERE has_any_column_privilege(role, c.oid, 'SELECT, INSERT, UPDATE')
      OR has_table_privilege(role, c.oid, 'DELETE, TRUNCATE')) AS accounts
FROM pg_class c
LEFT JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'tenant_id' AND NOT a.attisdropped
LEFT JOIN pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum
WHERE c.relnamespace = 'mrp'::regnamespace AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
ORDER BY c.relname
"""
_POLICIES = """
SELECT tablename AS name, policyname AS policy,
  permissive = 'PERMISSIVE' AND cmd = 'ALL' AND roles = '{mrp_app}'
    AND qual = :own AND with_check = :own AS standard,
  permissive = 'PERMISSIVE' AND roles = '{mrp_auth}' AS for_auth
FROM pg_policies WHERE schemaname = 'mrp'
"""
# Unique and exclusion constraints, and unique indexes without a constraint.
_KEYS = """
SELECT i.indrelid AS oid, k.relname AS key
FROM pg_index i JOIN pg_class k ON k.oid = i.indexrelid
JOIN pg_class c ON c.oid = i.indrelid AND c.relnamespace = 'mrp'::regnamespace
WHERE (i.indisunique OR i.indisexclusion) AND NOT EXISTS (
  SELECT FROM pg_attribute a
  WHERE a.attrelid = c.oid AND a.attname = 'tenant_id' AND a.attnum = ANY (i.indkey))
ORDER BY 2
"""
# `safe`: tenant_id refers to the company of the other row, or to the company table itself.
_REFERENCES = """
SELECT f.conrelid AS oid, f.conname AS key, target.relname AS target,
  EXISTS (SELECT FROM pg_attribute WHERE attrelid = f.confrelid AND attname = 'tenant_id'
          AND NOT attisdropped) AS target_has_company,
  EXISTS (
    SELECT FROM unnest(f.conkey, f.confkey) AS pair(own, other)
    JOIN pg_attribute a ON a.attrelid = f.conrelid AND a.attnum = pair.own
    JOIN pg_attribute b ON b.attrelid = f.confrelid AND b.attnum = pair.other
    WHERE a.attname = 'tenant_id'
      AND b.attname = CASE target.relname WHEN 'tenant' THEN 'id' ELSE 'tenant_id' END) AS safe
FROM pg_constraint f JOIN pg_class target ON target.oid = f.confrelid
WHERE f.contype = 'f' AND f.connamespace = 'mrp'::regnamespace
ORDER BY 2
"""
_DEFINER_FUNCTIONS = """
SELECT proname FROM pg_proc WHERE pronamespace = 'mrp'::regnamespace AND prosecdef ORDER BY 1
"""


async def find_problems(conn: AsyncConnection) -> list[str]:
    async def rows(sql: str, **values: str) -> Sequence[Any]:
        return (await conn.execute(text(sql), values)).all()

    relations = await rows(_RELATIONS)
    policies = await rows(_POLICIES, own=_OWN_ROWS)
    keys = await rows(_KEYS)
    references = await rows(_REFERENCES)

    problems = [
        f"function {row.proname}: SECURITY DEFINER bypasses the isolation"
        for row in await rows(_DEFINER_FUNCTIONS)
    ]
    for name in sorted(EXCEPTIONS.keys() - {r.name for r in relations}):
        problems.append(f"{name}: listed as an exception but does not exist")

    for r in relations:

        def report(problem: str, name: str = r.name) -> None:
            problems.append(f"{name}: {problem}")

        for account, tables in ACCOUNT_TABLES.items():
            if account in r.accounts and r.name not in tables:
                report(f"{account} has rights on it")
        if r.name in PRIVATE and "mrp_app" in r.accounts:
            report("mrp_app has rights on it")
        if r.kind == "v":
            if not r.invoker:
                report("a view needs security_invoker")
            continue
        if r.kind in ("m", "f"):
            report("materialized views and foreign tables have no row-level security")
            continue
        if r.name in EXCEPTIONS:
            continue
        if r.tenant_column is None:
            report("no tenant_id, and not listed as an exception")
            continue
        if not r.required:
            report("tenant_id may be empty")
        if r.default_value != "mrp.current_tenant_id()":
            report("tenant_id does not default to the current company")
        if not (r.enabled and r.forced):
            report("row-level security is not enabled and forced")
        own = [p for p in policies if p.name == r.name]
        if not own:
            report("no policy")
        for policy in own:
            allowed = policy.for_auth and r.name in COMPANY_TABLES_OF_AUTH
            if not policy.standard and not allowed:
                report(f"policy {policy.policy} is not the standard one")
        if len([p for p in own if p.standard]) > 1:
            report("more than one standard policy")
        for key in keys:
            if key.oid == r.oid:
                report(f"unique {key.key} does not include tenant_id")
        mine = [f for f in references if f.oid == r.oid]
        for f in mine:
            if (f.target_has_company or f.target == "tenant") and not f.safe:
                report(f"reference {f.key} does not include tenant_id")
        if not any(f.target == "tenant" and f.safe for f in mine):
            report("tenant_id does not refer to a company")
    return problems
