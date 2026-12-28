"""The background process: claim, renew, finish, retry, schedule (FR-PLAT-07).

Any number of these may run. Nothing at startup assumes this is the only one.
"""

import asyncio
import contextlib
import logging
import signal
import time
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.jobs import repository, service
from app.core.jobs.registry import JobContext, JobRegistry
from app.core.jobs.repository import ClaimedJob
from app.core.tenancy import company_scope

logger = logging.getLogger("app.worker")


@dataclass(frozen=True)
class WorkerOptions:
    lease_seconds: float = 60
    renew_seconds: float = 20
    poll_seconds: float = 1
    schedule_seconds: float = 10
    stop_seconds: float = 30
    retry_base_seconds: float = 10
    retry_max_seconds: float = 600


class Worker:
    def __init__(
        self,
        queue: async_sessionmaker[AsyncSession],
        sessionmaker: async_sessionmaker[AsyncSession],
        registry: JobRegistry,
        options: WorkerOptions | None = None,
    ) -> None:
        """`queue` uses the dispatcher's account and only touches the job table; the jobs
        themselves run with `sessionmaker`, limited to their company (FR-PLAT-16)."""
        self.queue = queue
        self.sessionmaker = sessionmaker
        self.registry = registry
        self.options = options or WorkerOptions()
        self.lease = timedelta(seconds=self.options.lease_seconds)

    async def run_once(self) -> bool:
        """Process at most one job; False when nothing was due."""
        async with self.queue.begin() as db:
            abandoned = await repository.fail_abandoned(db, self.registry.kinds)
            job = await repository.claim_next(db, self.registry.kinds, self.lease)
        for job_id, kind, tenant_id in abandoned:
            with company_scope(tenant_id):
                logger.error("job failed for good: %s %s LeaseExpired", kind, job_id)
        if job is None:
            return False
        with company_scope(job.tenant_id):
            await self._execute(job)
        return True

    async def schedule(self) -> None:
        async with self.queue.begin() as db:
            now = await repository.database_now(db)
            await service.enqueue_scheduled(db, self.registry.schedules, now)

    async def run(self, stop: asyncio.Event) -> None:
        """Until `stop`; then the current job gets `stop_seconds` to finish. An unfinished one
        keeps its lease, and another worker takes it when the lease runs out."""
        logger.info("worker started")
        main = asyncio.create_task(self._loop(stop))
        await stop.wait()
        done, _ = await asyncio.wait({main}, timeout=self.options.stop_seconds)
        if not done:
            logger.warning("worker stopped before its job finished")
            main.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await main
        logger.info("worker stopped")

    async def _loop(self, stop: asyncio.Event) -> None:
        next_schedule = 0.0
        while not stop.is_set():
            worked = False
            try:
                if time.monotonic() >= next_schedule:
                    await self.schedule()
                    next_schedule = time.monotonic() + self.options.schedule_seconds
                worked = await self.run_once()
            except Exception:  # e.g. the database restarts: keep trying
                logger.exception("worker pass failed")
            if not worked:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), self.options.poll_seconds)

    async def _execute(self, job: ClaimedJob) -> None:
        handler = self.registry.handlers[job.kind]
        context = JobContext(job.id, job.payload, job.attempts, self.sessionmaker)
        work = asyncio.ensure_future(handler(context))
        renewal = asyncio.create_task(self._keep_lease(job))
        try:
            await asyncio.wait({work, renewal}, return_when=asyncio.FIRST_COMPLETED)
            if not work.done():
                logger.warning("job lease lost, stopping: %s %s", job.kind, job.id)
                return
        finally:
            renewal.cancel()
            if not work.done():
                work.cancel()
                await asyncio.wait({work})
        if work.cancelled():
            await self._after_error(job, "CancelledError")
        elif (error := work.exception()) is not None:
            logger.error("job error: %s %s", job.kind, job.id, exc_info=error)
            await self._after_error(job, type(error).__name__)
        else:
            async with self.queue.begin() as db:
                held = await repository.mark_done(db, job)
            if not held:
                logger.warning("job finished after losing its lease: %s %s", job.kind, job.id)

    async def _keep_lease(self, job: ClaimedJob) -> None:
        """Returns when the lease is lost: taken by another worker, or not renewable in time."""
        expires = time.monotonic() + self.options.lease_seconds
        while True:
            await asyncio.sleep(self.options.renew_seconds)
            started = time.monotonic()
            try:
                async with (
                    asyncio.timeout(self.options.renew_seconds),
                    self.queue.begin() as db,
                ):
                    if not await repository.renew(db, job, self.lease):
                        return
                expires = started + self.options.lease_seconds
            except Exception as exc:  # a short database outage: the lease may still hold
                logger.warning("lease renewal failed: %s", type(exc).__name__)
                if time.monotonic() + self.options.renew_seconds >= expires:
                    return

    async def _after_error(self, job: ClaimedJob, error: str) -> None:
        final = job.attempts > job.max_retries
        seconds = min(
            self.options.retry_base_seconds * 2 ** (job.attempts - 1),
            self.options.retry_max_seconds,
        )
        async with self.queue.begin() as db:
            if final:
                held = await repository.mark_failed(db, job, error)
            else:
                held = await repository.requeue(db, job, error, timedelta(seconds=seconds))
        if final and held:
            logger.error("job failed for good: %s %s %s", job.kind, job.id, error)


def install_stop_signals(stop: asyncio.Event) -> None:
    for sig in (signal.SIGTERM, signal.SIGINT):
        # Windows has no asyncio signal handlers; there Ctrl+C interrupts the process.
        with contextlib.suppress(NotImplementedError):
            asyncio.get_running_loop().add_signal_handler(sig, stop.set)
