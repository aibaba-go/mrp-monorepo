import subprocess
import sys
from collections import Counter

from sqlalchemy import text

from app.core.jobs import service
from tests.conftest import API_ROOT


async def test_ac_plat_15_two_processes_run_each_job_once(queue, owner_engine, migrated):
    async with owner_engine.begin() as conn:
        await conn.execute(text("DROP TABLE IF EXISTS mrp.test_execution"))
        # no unique constraint: a second execution must be visible, not hidden by an error
        await conn.execute(text("CREATE TABLE mrp.test_execution (job_id uuid, worker text)"))
    async with queue.begin() as session:
        for _ in range(100):
            await service.enqueue(session, "record")

    workers = [
        subprocess.Popen(
            [sys.executable, "-m", "tests.concurrency.worker_process", name],
            cwd=API_ROOT,
            env=migrated.worker_env(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        for name in ("a", "b")
    ]
    try:
        for worker in workers:
            assert worker.stdout.readline().strip() == "ready"
        for worker in workers:
            worker.stdin.write("go\n")
            worker.stdin.flush()
        for worker in workers:
            assert worker.wait(timeout=60) == 0
    finally:
        for worker in workers:
            worker.kill()
            worker.communicate()

    async with queue.begin() as session:
        done = await session.scalar(text("SELECT count(*) FROM mrp.job WHERE status = 'done'"))
    async with owner_engine.begin() as conn:
        rows = (await conn.execute(text("SELECT job_id, worker FROM mrp.test_execution"))).all()
        await conn.execute(text("DROP TABLE mrp.test_execution"))
    assert done == 100
    assert len(rows) == 100
    assert len({row.job_id for row in rows}) == 100
    assert len(Counter(row.worker for row in rows)) == 2  # both took part
