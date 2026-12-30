"""All SQL for the `job` table. Every time comparison uses the database clock.

`insert_job` runs in the caller's company. Everything else needs the dispatcher's account,
which sees the jobs of all companies (FR-PLAT-16).
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import DateTime, and_, delete, exists, func, literal, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.jobs.models import Job
from app.core.tenant_tables import Tenant


@dataclass(frozen=True)
class ClaimedJob:
    id: uuid.UUID
    tenant_id: uuid.UUID | None
    kind: str
    payload: dict[str, Any]
    attempts: int
    max_retries: int
    lease_token: uuid.UUID


async def database_now(db: AsyncSession) -> datetime:
    return (await db.execute(select(func.now(type_=DateTime(timezone=True))))).scalar_one()


async def insert_job(
    db: AsyncSession,
    kind: str,
    payload: dict[str, Any],
    *,
    run_at: datetime | None,
    max_retries: int,
    dedupe_key: str | None,
) -> uuid.UUID | None:
    """The new job's ID, or None when `dedupe_key` already exists."""
    values: dict[str, Any] = {
        "kind": kind,
        "payload": payload,
        "max_retries": max_retries,
        "dedupe_key": dedupe_key,
    }
    if run_at is not None:
        values["run_at"] = run_at
    statement = (
        insert(Job)
        .values(**values)
        .on_conflict_do_nothing(
            index_elements=[Job.tenant_id, Job.dedupe_key], index_where=Job.dedupe_key.is_not(None)
        )
        .returning(Job.id)
    )
    return (await db.execute(statement)).scalar_one_or_none()


async def insert_for_companies(
    db: AsyncSession,
    kind: str,
    *,
    planned: datetime,
    spread: timedelta,
    max_retries: int,
    dedupe_key: str,
) -> int:
    """One job in each company that is active and was there at the planned time; how many are new.
    They begin at some moment of the `spread` from now, so that other jobs get their turn between
    them. No arguments: the dispatcher cannot tell a job anything about a company."""
    run_at = func.now(type_=DateTime(timezone=True)) + spread * func.random()
    there = exists().where(Job.tenant_id == Tenant.id, Job.dedupe_key == dedupe_key)
    companies = select(
        Tenant.id, literal(kind), run_at, literal(max_retries), literal(dedupe_key)
    ).where(Tenant.status == "active", Tenant.created_at <= planned, ~there)
    statement = (
        insert(Job)
        .from_select(["tenant_id", "kind", "run_at", "max_retries", "dedupe_key"], companies)
        .on_conflict_do_nothing(
            index_elements=[Job.tenant_id, Job.dedupe_key], index_where=Job.dedupe_key.is_not(None)
        )
        .returning(Job.id)
    )
    return len((await db.execute(statement)).all())


async def delete_done(db: AsyncSession, older_than: timedelta) -> None:
    old = Job.finished_at < func.now() - older_than
    await db.execute(delete(Job).where(Job.status == "done", old))


async def claim_next(db: AsyncSession, kinds: Sequence[str], lease: timedelta) -> ClaimedJob | None:
    """Take one due job, or one whose lease ran out. Counts as an attempt either way."""
    candidate = (
        select(Job)
        .where(
            Job.kind.in_(kinds),
            or_(
                and_(Job.status == "queued", Job.run_at <= func.now()),
                and_(
                    Job.status == "running",
                    Job.lease_until < func.now(),
                    Job.attempts <= Job.max_retries,
                ),
            ),
        )
        .order_by(Job.run_at, Job.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    job = (await db.execute(candidate)).scalar_one_or_none()
    if job is None:
        return None
    # The row stays locked until the caller commits.
    claimed = ClaimedJob(
        id=job.id,
        tenant_id=job.tenant_id,
        kind=job.kind,
        payload=job.payload,
        attempts=job.attempts + 1,
        max_retries=job.max_retries,
        lease_token=uuid.uuid4(),
    )
    await db.execute(
        update(Job)
        .where(Job.id == claimed.id)
        .values(
            status="running",
            attempts=claimed.attempts,
            lease_token=claimed.lease_token,
            lease_until=func.clock_timestamp() + lease,
        )
        .execution_options(synchronize_session=False)
    )
    return claimed


async def fail_abandoned(
    db: AsyncSession, kinds: Sequence[str]
) -> list[tuple[uuid.UUID, str, uuid.UUID | None]]:
    """(id, kind, company) of jobs whose worker vanished on the last allowed attempt: a job
    that kills its process must not run for ever."""
    statement = (
        update(Job)
        .where(
            Job.kind.in_(kinds),
            Job.status == "running",
            Job.lease_until < func.now(),
            Job.attempts > Job.max_retries,
        )
        .values(
            status="failed",
            lease_token=None,
            lease_until=None,
            last_error="LeaseExpired",
            finished_at=func.now(),
        )
        .returning(Job.id, Job.kind, Job.tenant_id)
        .execution_options(synchronize_session=False)
    )
    return [(row[0], row[1], row[2]) for row in await db.execute(statement)]


async def _update_held(db: AsyncSession, job: ClaimedJob, **values: Any) -> bool:
    """Write only while the lease token is still ours; False = another worker took over."""
    statement = (
        update(Job)
        .where(Job.id == job.id, Job.lease_token == job.lease_token)
        .values(**values)
        .returning(Job.id)
        .execution_options(synchronize_session=False)
    )
    return (await db.execute(statement)).scalar_one_or_none() is not None


async def renew(db: AsyncSession, job: ClaimedJob, lease: timedelta) -> bool:
    return await _update_held(db, job, lease_until=func.clock_timestamp() + lease)


async def mark_done(db: AsyncSession, job: ClaimedJob) -> bool:
    return await _update_held(
        db, job, status="done", lease_token=None, lease_until=None, finished_at=func.now()
    )


async def mark_failed(db: AsyncSession, job: ClaimedJob, error: str) -> bool:
    return await _update_held(
        db,
        job,
        status="failed",
        lease_token=None,
        lease_until=None,
        last_error=error,
        finished_at=func.now(),
    )


async def requeue(db: AsyncSession, job: ClaimedJob, error: str, delay: timedelta) -> bool:
    return await _update_held(
        db,
        job,
        status="queued",
        lease_token=None,
        lease_until=None,
        last_error=error,
        run_at=func.now() + delay,
    )
