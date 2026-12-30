"""The database keeps the companies apart (FR-PLAT-12 to 17, 20). `demo` provides two sample
business tables; company A has 2 items and company B has 3."""

import asyncio
import json
import subprocess
import sys
import uuid

import pytest
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError

from app.core.db import DatabaseAccountError, check_database, create_engine, create_sessionmaker
from app.core.jobs import service
from app.core.jobs.models import Job
from app.core.jobs.registry import JobRegistry
from app.core.logging_setup import JsonFormatter, configure_logging
from app.core.tenancy import company_scope
from app.core.tenant_tables import Tenant
from app.workers.loop import Worker, WorkerOptions
from tests.conftest import API_ROOT, api_settings, process_env, request
from tests.demo_tables import DemoItem, DemoLine

REFUSED = "violates row-level security policy"


async def run(db, company, statement):
    with company_scope(company):
        async with db.begin() as session:
            result = await session.execute(statement)
            return result.rowcount if statement.is_dml else result.scalars().all()


async def owners(db, company) -> list[uuid.UUID]:
    """The company of every item that is visible, without any condition in the query."""
    return await run(db, company, select(DemoItem.tenant_id))


async def one_id(db, company) -> uuid.UUID:
    return (await run(db, company, select(DemoItem.id).order_by(DemoItem.number)))[0]


async def test_ac_plat_33_new_record_belongs_to_the_current_company(db, demo):
    with company_scope(demo.a):
        async with db.begin() as session:
            item = DemoItem(number="new")
            session.add(item)
        assert item.tenant_id == demo.a
    assert await run(db, demo.a, select(DemoItem.id).where(DemoItem.number == "new")) == [item.id]


async def test_ac_plat_34_no_record_for_another_company(db, demo):
    with pytest.raises(DBAPIError, match=REFUSED):
        await run(db, demo.a, DemoItem.__table__.insert().values(tenant_id=demo.b, number="x"))
    with pytest.raises(DBAPIError, match=REFUSED):
        mine = await one_id(db, demo.a)
        await run(db, demo.a, update(DemoItem).where(DemoItem.id == mine).values(tenant_id=demo.b))
    assert len(await owners(db, demo.a)) == 2
    assert len(await owners(db, demo.b)) == 3


async def test_ac_plat_35_query_without_a_condition(db, demo):
    assert await owners(db, demo.a) == [demo.a] * 2
    assert await run(db, demo.a, select(func.count()).select_from(DemoItem)) == [2]


async def test_ac_plat_36_record_of_another_company_looks_missing(db, demo):
    theirs = await one_id(db, demo.b)
    for item_id in (theirs, uuid.uuid4()):
        this = DemoItem.id == item_id
        assert await run(db, demo.a, select(DemoItem.id).where(this)) == []
        assert await run(db, demo.a, update(DemoItem).where(this).values(number="x")) == 0
        assert await run(db, demo.a, delete(DemoItem).where(this)) == 0
    numbers = await run(db, demo.b, select(DemoItem.number).order_by(DemoItem.number))
    assert numbers == ["PO-0001", "PO-0002", "PO-0003"]


async def test_ac_plat_37_no_company_no_access(db, demo):
    assert await owners(db, None) == []
    with pytest.raises(DBAPIError, match=REFUSED):
        await run(db, None, DemoItem.__table__.insert().values(number="x"))
    assert await run(db, None, select(Tenant.id)) == []


async def test_ac_plat_38_after_commit_and_rollback(db, demo):
    query = select(DemoItem.tenant_id)
    with company_scope(demo.a):
        async with db() as session:
            for end in (session.commit, session.rollback, session.commit):
                assert (await session.scalars(query)).all() == [demo.a] * 2
                await end()
            async with session.begin_nested():
                assert (await session.scalars(query)).all() == [demo.a] * 2


async def test_ac_plat_39_reused_connection(migrated, demo):
    engine = create_engine(migrated.app, pool_size=1)
    db = create_sessionmaker(engine)
    connections = set()
    for company, expected in ((demo.a, [demo.a] * 2), (None, []), (demo.b, [demo.b] * 3)):
        assert await owners(db, company) == expected
        connections.update(await run(db, company, select(func.pg_backend_pid())))
    await engine.dispose()
    assert len(connections) == 1


async def test_ac_plat_40_two_companies_at_the_same_time(db, demo):
    async def read(company):
        with company_scope(company):
            async with db() as session:
                first = (await session.scalars(select(DemoItem.tenant_id))).all()
                await session.commit()  # gives the connection back in between
                await asyncio.sleep(0)
                return first + (await session.scalars(select(DemoItem.tenant_id))).all()

    order = [demo.a, demo.b] * 50
    results = await asyncio.gather(*(read(company) for company in order))
    for company, result in zip(order, results, strict=True):
        assert result == [company] * (4 if company == demo.a else 6)


async def test_ac_plat_41_reference_to_another_company(db, demo):
    async def refer(item_id) -> str:
        with pytest.raises(IntegrityError) as error:
            await run(db, demo.a, DemoLine.__table__.insert().values(item_id=item_id))
        return str(error.value.orig).replace(str(item_id), "ID")

    assert await refer(await one_id(db, demo.b)) == await refer(uuid.uuid4())
    own = await one_id(db, demo.a)
    assert await run(db, demo.a, DemoLine.__table__.insert().values(item_id=own)) == 1


async def test_ac_plat_42_same_number_in_two_companies(db, demo):
    new = DemoItem.__table__.insert().values(number="PO-0003")  # B has it, A does not
    assert await run(db, demo.a, new) == 1
    with pytest.raises(IntegrityError, match="duplicate key"):
        await run(db, demo.a, new)
    # not even the internal ID of another company's record can be found out by a conflict
    theirs = await one_id(db, demo.b)
    same_id = DemoItem.__table__.insert().values(id=theirs, number="same-id")
    assert await run(db, demo.a, same_id) == 1


def reader(seen: list) -> JobRegistry:
    async def read(context):
        async with context.sessionmaker() as session:
            seen.append((await session.scalars(select(DemoItem.tenant_id))).all())

    registry = JobRegistry()
    registry.register("read", read)
    return registry


async def enqueue(db, company, **options):
    with company_scope(company):
        async with db.begin() as session:
            return await service.enqueue(session, "read", **options)


async def test_ac_plat_43_job_runs_in_its_company(db, queue, demo):
    seen = []
    await enqueue(db, demo.a)
    await enqueue(db, demo.b)
    worker = Worker(queue, db, reader(seen))
    assert [await worker.run_once() for _ in range(3)] == [True, True, False]
    assert seen == [[demo.a] * 2, [demo.b] * 3]


async def test_ac_plat_44_job_of_the_platform_reads_nothing(db, queue, demo):
    seen = []
    await enqueue(queue, None)
    assert await Worker(queue, db, reader(seen)).run_once() is True
    assert seen == [[]]


async def test_ac_plat_45_dispatcher_reads_only_jobs(db, queue, demo):
    await enqueue(db, demo.a)
    assert await run(queue, None, select(Job.tenant_id)) == [demo.a]
    for table in ("demo_item", "tenant"):
        for company in (None, demo.a):
            with pytest.raises(ProgrammingError, match="permission denied"):
                await run(queue, company, text(f"SELECT * FROM mrp.{table}"))
    for change in ({"tenant_id": demo.b}, {"payload": {"n": 2}}, {"kind": "other"}):
        with pytest.raises(ProgrammingError, match="permission denied"):
            await run(queue, None, update(Job).values(**change))
    # In a company it creates only what a schedule says, and tells the job nothing.
    for more in ({}, {"dedupe_key": "k", "payload": {"n": 1}}):
        new = Job.__table__.insert().values(kind="read", tenant_id=demo.a, **more)
        with pytest.raises(DBAPIError, match=REFUSED):
            await run(queue, None, new)
    with pytest.raises(ProgrammingError, match="permission denied"):
        await run(queue, None, text("SELECT name FROM mrp.tenant"))


async def test_ac_plat_46_jobs_of_another_company(db, queue, demo):
    await enqueue(db, demo.b)
    assert await run(db, demo.a, select(Job.id)) == []
    for company in (demo.a, None):
        for owner in (demo.b, None):
            new = Job.__table__.insert().values(kind="read", tenant_id=owner)
            with pytest.raises(DBAPIError, match=REFUSED):
                await run(db, company, new)
    assert await run(queue, None, select(Job.tenant_id)) == [demo.b]


async def test_dedupe_key_belongs_to_the_company(db, demo):
    assert await enqueue(db, demo.a, dedupe_key="k") is not None
    assert await enqueue(db, demo.b, dedupe_key="k") is not None
    assert await enqueue(db, demo.a, dedupe_key="k") is None
    assert None not in [await enqueue(db, demo.a) for _ in range(2)]  # no key, no limit


async def test_worker_log_carries_the_company(db, queue, demo, caplog):
    """FR-PLAT-19 for jobs: also the messages of the worker about the job."""
    configure_logging()

    async def fails(context):
        raise ValueError

    registry = JobRegistry()
    registry.register("read", fails)
    await enqueue(db, demo.a, max_retries=0)
    await Worker(queue, db, registry, WorkerOptions(retry_base_seconds=0)).run_once()
    entries = [json.loads(JsonFormatter().format(r)) for r in caplog.records]
    about_job = [e for e in entries if e["logger"] == "app.worker"]
    assert len(about_job) == 2
    assert {e["tenant_id"] for e in about_job} == {str(demo.a)}


@pytest.mark.parametrize("account", ["admin", "migrator"])
async def test_ac_plat_47_powerful_account_does_not_start(migrated, account):
    settings = getattr(migrated, account)
    password = settings.db_password.get_secret_value()
    with pytest.raises(DatabaseAccountError, match="too many rights") as error:
        await request(api_settings(settings, migrated.auth), "/api/v1/health/ready")
    assert settings.db_user in str(error.value)
    assert password not in str(error.value)

    env = {**process_env(settings), "DB_DISPATCHER_PASSWORD": password}
    env["DB_DISPATCHER_USER"] = settings.db_user
    command = [sys.executable, "-m", "app.cli", "worker"]
    worker = await asyncio.to_thread(
        subprocess.run, command, cwd=API_ROOT, env=env, capture_output=True, text=True, timeout=30
    )
    assert worker.returncode != 0
    assert "too many rights" in worker.stderr
    assert password not in worker.stdout + worker.stderr


async def test_powerful_account_is_also_refused_after_startup(migrated):
    """The database was down at startup, so the check happens on the first connection."""
    engine = create_engine(migrated.admin)
    assert await check_database(engine) is False
    await engine.dispose()


async def test_account_that_can_become_the_owner_is_refused(migrated, admin_engine):
    async with admin_engine.begin() as conn:
        await conn.execute(text("GRANT mrp_test_migrator TO mrp_test_app"))
    try:
        with pytest.raises(DatabaseAccountError):
            await request(migrated.api, "/api/v1/health/ready")
    finally:
        async with admin_engine.begin() as conn:
            await conn.execute(text("REVOKE mrp_test_migrator FROM mrp_test_app"))


@pytest.mark.parametrize(
    "statement",
    [
        "ALTER TABLE mrp.demo_item DISABLE ROW LEVEL SECURITY",
        "ALTER TABLE mrp.demo_item NO FORCE ROW LEVEL SECURITY",
        "DROP POLICY company ON mrp.demo_item",
        "ALTER POLICY company ON mrp.demo_item USING (true)",
        "CREATE POLICY open ON mrp.demo_item USING (true)",
        "CREATE OR REPLACE FUNCTION mrp.current_tenant_id() RETURNS uuid LANGUAGE sql RETURN NULL",
        "SET ROLE mrp_test_migrator",
        "SET row_security = off; SELECT * FROM mrp.demo_item",
    ],
)
async def test_ac_plat_48_isolation_cannot_be_switched_off(migrated, demo, statement):
    engine = create_engine(migrated.app)
    with pytest.raises(DBAPIError):
        async with engine.begin() as conn:
            for part in statement.split("; "):
                await conn.execute(text(part))
    assert await owners(create_sessionmaker(engine), demo.a) == [demo.a] * 2
    await engine.dispose()


async def test_ac_plat_53_operator_reads_two_companies(db, demo):
    async with db() as session:
        for company, count in ((demo.a, 2), (demo.b, 3)):
            with company_scope(company):
                assert (await session.scalars(select(DemoItem.tenant_id))).all() == [
                    company
                ] * count
                await session.commit()


async def test_ac_plat_54_operator_changes_the_chosen_company(db, demo):
    mine, theirs = await one_id(db, demo.a), await one_id(db, demo.b)
    for item_id, changed in ((mine, 1), (theirs, 0)):
        change = update(DemoItem).where(DemoItem.id == item_id).values(number="changed")
        assert await run(db, demo.a, change) == changed
    assert await run(db, demo.a, select(DemoItem.number).where(DemoItem.id == mine)) == ["changed"]
    assert await run(db, demo.b, select(DemoItem.number).where(DemoItem.id == theirs)) == [
        "PO-0001"
    ]
