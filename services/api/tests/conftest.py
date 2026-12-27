import asyncio
import os
import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest
from asgi_lifespan import LifespanManager
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from app.config import Settings
from app.core.db import SCHEMA, create_sessionmaker, database_url
from app.main import create_app
from tests.db_target_guard import UnsafeTestDatabaseError, check_test_db_target

API_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def settings() -> Settings:
    return Settings(
        db_host="db.invalid",
        db_name="mrp_test_none",
        db_user="tester",
        db_password=SecretStr("test-password-value"),
        app_version="test-sha",
    )


@pytest.fixture
async def silent_server() -> AsyncIterator[int]:
    """Accepts connections and never answers, like a hung database. Yields its port."""
    writers: list[asyncio.StreamWriter] = []

    async def on_connect(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        writers.append(writer)

    server = await asyncio.start_server(on_connect, "127.0.0.1", 0)
    yield server.sockets[0].getsockname()[1]
    for writer in writers:
        writer.close()
    server.close()


async def request(settings: Settings, *paths: str, routes=None) -> list[httpx.Response]:
    """Run the whole app with its lifespan and GET each path."""
    app = create_app(settings)
    for path, endpoint in (routes or {}).items():
        app.add_api_route(path, endpoint, methods=["GET"])
    async with LifespanManager(app) as manager:
        transport = httpx.ASGITransport(app=manager.app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return [await client.get(path) for path in paths]


def read_test_settings() -> Settings:
    names = ["TEST_DB_HOST", "TEST_DB_PORT", "TEST_DB_NAME", "TEST_DB_USER", "TEST_DB_PASSWORD"]
    if not all(os.environ.get(name) for name in names):
        if os.environ.get("REQUIRE_INTEGRATION") == "1":
            pytest.fail("integration database not configured (TEST_DB_*)")
        pytest.skip("integration database not configured (TEST_DB_*)")
    try:
        check_test_db_target(os.environ["TEST_DB_HOST"], os.environ["TEST_DB_NAME"])
    except UnsafeTestDatabaseError as exc:
        pytest.fail(str(exc), pytrace=False)
    return Settings(
        db_host=os.environ["TEST_DB_HOST"],
        db_port=int(os.environ["TEST_DB_PORT"]),
        db_name=os.environ["TEST_DB_NAME"],
        db_user=os.environ["TEST_DB_USER"],
        db_password=SecretStr(os.environ["TEST_DB_PASSWORD"]),
        app_version="test-sha",
    )


def process_env(settings: Settings) -> dict[str, str]:
    """Environment for a child process that uses the test database."""
    return {
        **os.environ,
        "DB_HOST": settings.db_host,
        "DB_PORT": str(settings.db_port),
        "DB_NAME": settings.db_name,
        "DB_USER": settings.db_user,
        "DB_PASSWORD": settings.db_password.get_secret_value(),
    }


def alembic(settings: Settings, *args: str) -> None:
    subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=API_ROOT,
        env=process_env(settings),
        check=True,
    )


@pytest.fixture(scope="session")
def migrated() -> Iterator[Settings]:
    """The test database with a fresh schema at the latest migration."""
    settings = read_test_settings()

    async def reset() -> None:
        engine = create_async_engine(database_url(settings))
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
            exists = await conn.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = 'mrp_app'"))
            if not exists:
                await conn.execute(text("CREATE ROLE mrp_app NOLOGIN"))
        await engine.dispose()

    asyncio.run(reset())
    alembic(settings, "upgrade", "head")
    yield settings


@pytest.fixture
async def admin_engine(migrated: Settings) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(database_url(migrated))
    yield engine
    await engine.dispose()


@pytest.fixture
async def db(migrated: Settings, admin_engine: AsyncEngine) -> AsyncIterator[async_sessionmaker]:
    """Sessions that act as mrp_app, over an empty job table."""
    async with admin_engine.begin() as conn:
        await conn.execute(text("TRUNCATE mrp.job"))
    engine = create_async_engine(
        database_url(migrated), connect_args={"server_settings": {"role": "mrp_app"}}
    )
    yield create_sessionmaker(engine)
    await engine.dispose()
