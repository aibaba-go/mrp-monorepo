"""A real worker process with a test job: `python -m tests.concurrency.worker_process <name>`.

It records every execution in mrp.test_execution and stops when the queue is empty."""

import asyncio
import sys

from sqlalchemy import text

from app.config import load_worker_settings
from app.core.db import create_engine, create_sessionmaker
from app.core.jobs.registry import JobContext, JobRegistry
from app.workers.loop import Worker


async def main(name: str) -> None:
    settings = load_worker_settings()
    engine = create_engine(settings)
    queue_engine = create_engine(settings.for_dispatcher())
    sessionmaker = create_sessionmaker(engine)

    async def record(context: JobContext) -> None:
        async with sessionmaker.begin() as db:
            await db.execute(
                text("INSERT INTO mrp.test_execution (job_id, worker) VALUES (:job, :worker)"),
                {"job": context.job_id, "worker": name},
            )
        await asyncio.sleep(0.02)

    registry = JobRegistry()
    registry.register("record", record)
    worker = Worker(create_sessionmaker(queue_engine), sessionmaker, registry)
    print("ready", flush=True)
    sys.stdin.readline()  # both processes start working at the same moment
    while await worker.run_once():
        pass
    await engine.dispose()
    await queue_engine.dispose()


asyncio.run(main(sys.argv[1]))
