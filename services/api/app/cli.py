"""Server commands: `python -m app.cli <command>`."""

import argparse
import asyncio
import contextlib
import sys

from app.config import load_worker_settings
from app.core.db import create_engine, create_sessionmaker, verify_account
from app.core.logging_setup import configure_logging
from app.workers.loop import Worker, install_stop_signals
from app.workers.registry import build_registry


async def _worker() -> int:
    settings = load_worker_settings()
    configure_logging()
    engine = create_engine(settings)
    queue_engine = create_engine(settings.for_dispatcher())
    try:
        await verify_account(engine)
        await verify_account(queue_engine)
        stop = asyncio.Event()
        install_stop_signals(stop)
        worker = Worker(
            queue=create_sessionmaker(queue_engine),
            sessionmaker=create_sessionmaker(engine),
            registry=build_registry(),
        )
        await worker.run(stop)
        return 0
    finally:
        await engine.dispose()
        await queue_engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("worker", help="process background jobs until stopped")
    parser.parse_args(argv)
    with contextlib.suppress(KeyboardInterrupt):
        return asyncio.run(_worker())
    return 0


if __name__ == "__main__":
    sys.exit(main())
