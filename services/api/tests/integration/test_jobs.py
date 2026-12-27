"""The job queue and worker on a real database (FR-PLAT-07). A second worker is a second
Worker object with its own connections, or a second process in tests/concurrency."""

import asyncio
import logging
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select, text, update

from app.core.jobs import repository, service
from app.core.jobs.models import Job
from app.core.jobs.registry import DailySchedule, JobRegistry
from app.workers.loop import Worker, WorkerOptions

LEASE = timedelta(seconds=60)
NO_WAIT = WorkerOptions(retry_base_seconds=0)


def registry_with(handler, kind: str = "demo") -> JobRegistry:
    registry = JobRegistry()
    registry.register(kind, handler)
    return registry


async def add(db, **options):
    async with db.begin() as session:
        return await service.enqueue(session, "demo", {"n": 1}, **options)


async def claim(db):
    async with db.begin() as session:
        return await repository.claim_next(session, ["demo"], LEASE)


async def expire_leases(db) -> None:
    """As if the 60 seconds had passed."""
    async with db.begin() as session:
        past = func.now() - timedelta(seconds=1)
        await session.execute(update(Job).where(Job.status == "running").values(lease_until=past))


async def only_job(db) -> Job:
    async with db() as session:
        return (await session.execute(select(Job))).scalar_one()


async def test_job_is_enqueued_with_the_callers_transaction(db):
    async with db() as session:
        await service.enqueue(session, "demo")
        await session.rollback()
    assert await claim(db) is None


async def test_job_waits_for_its_time_and_other_kinds_are_left_alone(db):
    async with db.begin() as session:
        later = await session.scalar(select(func.now() + timedelta(hours=1)))
        await service.enqueue(session, "demo", run_at=later)
        await service.enqueue(session, "other")
    assert await claim(db) is None


async def test_done_job_records_payload_and_attempt(db):
    seen = []

    async def handler(context):
        seen.append((context.payload, context.attempt))

    await add(db)
    worker = Worker(db, registry_with(handler))
    assert await worker.run_once() is True
    assert await worker.run_once() is False
    assert seen == [({"n": 1}, 1)]
    job = await only_job(db)
    assert (job.status, job.lease_token) == ("done", None)
    assert job.finished_at is not None


async def test_ac_plat_16_new_worker_leaves_a_running_job_alone(db):
    started, finish = asyncio.Event(), asyncio.Event()
    runs = []

    async def slow(context):
        runs.append("a")
        started.set()
        await finish.wait()

    async def intruder(context):
        runs.append("b")

    await add(db)
    first = asyncio.create_task(Worker(db, registry_with(slow)).run_once())
    await started.wait()
    assert await Worker(db, registry_with(intruder)).run_once() is False
    finish.set()
    assert await first is True
    assert runs == ["a"]
    assert (await only_job(db)).status == "done"


async def test_ac_plat_17_expired_job_is_taken_over(db):
    runs = []

    async def handler(context):
        runs.append(context.attempt)

    await add(db)
    abandoned = await claim(db)  # worker A takes it and dies
    worker_b = Worker(db, registry_with(handler))
    assert await worker_b.run_once() is False  # the lease still holds
    await expire_leases(db)
    assert await worker_b.run_once() is True
    assert runs == [2]
    # A wakes up after all: it may not write any result
    async with db.begin() as session:
        assert await repository.renew(session, abandoned, LEASE) is False
        assert await repository.mark_failed(session, abandoned, "X") is False
    assert (await only_job(db)).status == "done"


async def test_lease_is_about_60_seconds(db):
    await add(db)
    await claim(db)
    async with db() as session:
        left = await session.scalar(select(Job.lease_until - func.now()))
    assert timedelta(seconds=55) < left <= timedelta(seconds=61)


async def test_long_job_keeps_its_lease(db):
    started = asyncio.Event()

    async def longer_than_the_lease(context):
        started.set()
        await asyncio.sleep(1.5)

    async def intruder(context):
        raise AssertionError("taken over although the lease was renewed")

    await add(db)
    options = WorkerOptions(lease_seconds=0.9, renew_seconds=0.2)
    first = asyncio.create_task(
        Worker(db, registry_with(longer_than_the_lease), options).run_once()
    )
    await started.wait()
    second = Worker(db, registry_with(intruder), options)
    while not first.done():
        assert await second.run_once() is False or first.done()
        await asyncio.sleep(0.1)
    job = await only_job(db)
    assert (job.status, job.attempts) == ("done", 1)


async def test_worker_stops_a_job_whose_lease_was_lost(db):
    cancelled = asyncio.Event()

    async def handler(context):
        async with context.sessionmaker.begin() as session:
            await session.execute(update(Job).values(lease_token=func.gen_random_uuid()))
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    await add(db)
    options = WorkerOptions(renew_seconds=0.1)
    await asyncio.wait_for(Worker(db, registry_with(handler), options).run_once(), 5)
    assert cancelled.is_set()
    assert (await only_job(db)).status == "running"  # it belongs to the other worker now


async def test_ac_plat_18_a_planned_time_creates_one_job(db):
    zone = ZoneInfo("Asia/Bangkok")
    schedules = [DailySchedule("demo", time(2, 0), zone)]

    async def tick(now):
        async with db.begin() as session:
            return await service.enqueue_scheduled(session, schedules, now)

    before = datetime(2027, 1, 10, 1, 59, tzinfo=zone)
    at = datetime(2027, 1, 10, 2, 0, tzinfo=zone)
    assert await tick(before) == 1  # yesterday's, missed
    assert sum(await asyncio.gather(*(tick(at) for _ in range(8)))) == 1
    assert await tick(at + timedelta(hours=5)) == 0
    # three days without any worker: only the latest time is made up for
    assert await tick(at + timedelta(days=3, hours=1)) == 1


async def test_ac_plat_19_final_failure_after_three_retries(db, caplog):
    runs = []

    async def fails(context):
        runs.append(context.attempt)
        raise ValueError("price 12.50 of customer X")

    await add(db)  # the default limit is 3 retries
    worker = Worker(db, registry_with(fails), NO_WAIT)
    with caplog.at_level(logging.INFO):
        for _ in range(4):
            assert await worker.run_once() is True
        assert await worker.run_once() is False
    assert runs == [1, 2, 3, 4]
    job = await only_job(db)
    assert (job.status, job.last_error) == ("failed", "ValueError")
    final = [r.getMessage() for r in caplog.records if "failed for good" in r.getMessage()]
    assert final == [f"job failed for good: demo {job.id} ValueError"]


async def test_failed_attempt_waits_before_the_retry(db):
    async def fails(context):
        raise ValueError

    await add(db)
    worker = Worker(db, registry_with(fails))
    assert await worker.run_once() is True
    assert await worker.run_once() is False  # not due for 10 seconds
    async with db() as session:
        wait = await session.scalar(select(Job.run_at - func.now()))
    assert timedelta(seconds=5) < wait <= timedelta(seconds=10)


async def test_job_that_kills_its_worker_does_not_run_for_ever(db, caplog):
    async def handler(context):
        raise AssertionError("must not run again")

    await add(db, max_retries=0)
    await claim(db)
    await expire_leases(db)
    assert await Worker(db, registry_with(handler)).run_once() is False
    job = await only_job(db)
    assert (job.status, job.last_error) == ("failed", "LeaseExpired")
    assert "failed for good" in caplog.text


@pytest.mark.parametrize(("seconds", "status"), [(0.3, "done"), (30, "running")])
async def test_worker_stop_gives_the_job_time_to_finish(db, seconds, status):
    started = asyncio.Event()

    async def handler(context):
        started.set()
        await asyncio.sleep(seconds)

    await add(db)
    await add(db)
    stop = asyncio.Event()
    options = WorkerOptions(stop_seconds=1)
    running = asyncio.create_task(Worker(db, registry_with(handler), options).run(stop))
    await asyncio.wait_for(started.wait(), 5)
    stop.set()
    await asyncio.wait_for(running, 5)
    async with db() as session:
        states = (await session.execute(select(Job.status))).scalars().all()
    assert sorted(states) == sorted([status, "queued"])  # and no second job was started


async def test_worker_survives_a_database_error(db, admin_engine):
    done = asyncio.Event()

    async def handler(context):
        done.set()

    stop = asyncio.Event()
    options = WorkerOptions(poll_seconds=0.05)
    running = asyncio.create_task(Worker(db, registry_with(handler), options).run(stop))
    async with admin_engine.begin() as conn:
        await conn.execute(text("ALTER TABLE mrp.job RENAME TO job_away"))
    await asyncio.sleep(0.3)
    async with admin_engine.begin() as conn:
        await conn.execute(text("ALTER TABLE mrp.job_away RENAME TO job"))
    await add(db)
    await asyncio.wait_for(done.wait(), 5)
    stop.set()
    await asyncio.wait_for(running, 5)
