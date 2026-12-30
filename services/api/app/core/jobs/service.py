"""What other code may call: put a job in the queue, inside the caller's transaction."""

import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.jobs import repository
from app.core.jobs.registry import DailySchedule

DEFAULT_MAX_RETRIES = 3


async def enqueue(
    db: AsyncSession,
    kind: str,
    payload: dict[str, Any] | None = None,
    *,
    run_at: datetime | None = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
    dedupe_key: str | None = None,
) -> uuid.UUID | None:
    """Does not commit: the job appears together with the caller's own changes, or not at all.
    It belongs to the current company and runs there. Returns None when this company already
    has a job with this `dedupe_key`."""
    return await repository.insert_job(
        db, kind, payload or {}, run_at=run_at, max_retries=max_retries, dedupe_key=dedupe_key
    )


async def forget_done(db: AsyncSession) -> None:
    """Jobs of the current company that are done since a month. Those that have failed stay."""
    await repository.delete_done(db, timedelta(days=30))


async def enqueue_scheduled(
    db: AsyncSession, schedules: Iterable[DailySchedule], now: datetime
) -> int:
    """Jobs of the platform or one for each company, so this needs the dispatcher's account.
    Every worker calls this; the unique `dedupe_key` lets only the first one win. After a long stop
    only the latest missed time is made up for."""
    created = 0
    for schedule in schedules:
        planned = schedule.latest_due(now)
        key = f"{schedule.kind}@{planned.astimezone(UTC).isoformat()}"
        if schedule.every_company:
            created += await repository.insert_for_companies(
                db,
                schedule.kind,
                planned=planned,
                spread=schedule.spread,
                max_retries=DEFAULT_MAX_RETRIES,
                dedupe_key=key,
            )
        elif await enqueue(db, schedule.kind, run_at=planned, dedupe_key=key):
            created += 1
    return created
