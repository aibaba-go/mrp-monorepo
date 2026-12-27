"""Server commands: `python -m app.cli <command>`."""

import argparse
import asyncio
import contextlib
import sys

from app.config import load_settings
from app.core.db import create_engine, create_sessionmaker
from app.core.logging_setup import configure_logging
from app.workers.loop import Worker, install_stop_signals
from app.workers.registry import build_registry


async def _worker() -> int:
    settings = load_settings()
    configure_logging()
    engine = create_engine(settings)
    try:
        stop = asyncio.Event()
        install_stop_signals(stop)
        await Worker(create_sessionmaker(engine), build_registry()).run(stop)
        return 0
    finally:
        await engine.dispose()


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
