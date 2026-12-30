"""Server commands: `python -m app.cli <command>`.

    worker                                               process background jobs
    operator create|set-password|enable|disable <name>   accounts of the platform's staff
    check-stock <company id>                             the nightly check of one company, now

The password of an operator is typed in, or read from standard input when that is no terminal;
it is never an argument, which other users of the server could see.
"""

import argparse
import asyncio
import contextlib
import getpass
import sys
import uuid

from sqlalchemy import select

from app.config import load_api_settings, load_worker_settings
from app.core.db import create_engine, create_sessionmaker, verify_account
from app.core.errors import AppError
from app.core.logging_setup import configure_logging
from app.core.tenancy import company_scope
from app.core.tenant_tables import Tenant
from app.modules.platform import service as platform
from app.workers import stock_check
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


def _read_password() -> str:
    if not sys.stdin.isatty():
        return sys.stdin.readline().rstrip("\r\n")
    password = getpass.getpass("Password: ")
    if getpass.getpass("Again: ") != password:
        raise SystemExit("The two passwords differ; nothing was changed.")
    return password


async def _operator(action: str, username: str) -> int:
    password = _read_password() if action in ("create", "set-password") else ""
    engine = create_engine(load_api_settings().for_auth())
    auth = create_sessionmaker(engine)
    try:
        if action == "create":
            await platform.create_operator(auth, username, password)
        elif action == "set-password":
            await platform.set_operator_password(auth, username, password)
        else:
            await platform.set_operator_active(auth, username, action == "enable")
    except AppError as error:
        print(f"operator {action}: {error.message_key} {error.details or ''}", file=sys.stderr)
        return 1
    finally:
        await engine.dispose()
    print(f"operator {platform.normal(username)}: {action} done")
    return 0


async def _check_stock(company_id: uuid.UUID) -> int:
    """1 when there are differences, for scripts."""
    settings = load_worker_settings()
    configure_logging()
    engine = create_engine(settings)
    try:
        await verify_account(engine)
        with company_scope(company_id):
            async with create_sessionmaker(engine)() as db:
                if (await db.execute(select(Tenant.id))).scalar_one_or_none() is None:
                    print("There is no such company.", file=sys.stderr)
                    return 2
            found = await stock_check.check(create_sessionmaker(engine))
    finally:
        await engine.dispose()
    for one in found:
        print(f"{one.check} {one.name}: expected {one.expected}, found {one.found}")
    print(f"{len(found)} differences")
    return 1 if found else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("worker", help="process background jobs until stopped")
    operator = commands.add_parser("operator", help="accounts of the platform's staff")
    operator.add_argument("action", choices=["create", "set-password", "enable", "disable"])
    operator.add_argument("username")
    check = commands.add_parser("check-stock", help="check the stock of a company now")
    check.add_argument("company", type=uuid.UUID)
    args = parser.parse_args(argv)
    if args.command == "check-stock":
        return asyncio.run(_check_stock(args.company))
    if args.command == "operator":
        return asyncio.run(_operator(args.action, args.username))
    with contextlib.suppress(KeyboardInterrupt):
        return asyncio.run(_worker())
    return 0


if __name__ == "__main__":
    sys.exit(main())
