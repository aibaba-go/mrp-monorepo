import asyncio
import os
import secrets
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from pathlib import Path

import httpx
import pytest
from asgi_lifespan import LifespanManager
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from app.config import ApiSettings, Settings
from app.core.db import SCHEMA, Base, create_engine, create_sessionmaker, database_url
from app.core.tenancy import company_scope
from app.core.tenant_tables import protect_table
from app.main import create_app
from tests.db_target_guard import UnsafeTestDatabaseError, check_test_db_target
from tests.demo_tables import DemoItem, DemoLine

API_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def settings() -> ApiSettings:
    return ApiSettings(
        db_host="db.invalid",
        db_name="mrp_test_none",
        db_user="tester",
        db_password=SecretStr("test-password-value"),
        db_auth_password=SecretStr("test-password-value"),
        app_host="http://test",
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


async def request(settings: ApiSettings, *paths: str, routes=None) -> list[httpx.Response]:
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


def api_settings(account: Settings, auth: Settings) -> ApiSettings:
    return ApiSettings(
        **account.model_dump(),
        db_auth_user=auth.db_user,
        db_auth_password=auth.db_password,
        app_host="http://test",
    )


@dataclass(frozen=True)
class TestDatabase:
    """The migrated test database, by account. All but `admin` have the rights of a server."""

    __test__ = False
    admin: Settings
    migrator: Settings
    app: Settings
    dispatcher: Settings
    auth: Settings

    @property
    def api(self) -> ApiSettings:
        return api_settings(self.app, self.auth)

    def worker_env(self) -> dict[str, str]:
        return {
            **process_env(self.app),
            "DB_DISPATCHER_USER": self.dispatcher.db_user,
            "DB_DISPATCHER_PASSWORD": self.dispatcher.db_password.get_secret_value(),
        }


@pytest.fixture(scope="session")
def migrated() -> Iterator[TestDatabase]:
    """A fresh schema at the latest migration, owned by an ordinary account.

    The tests sign in with accounts of their own that belong to the real roles: `pnpm dev` uses
    the real ones in the same local cluster, so their passwords must not change."""
    admin = read_test_settings()

    def account(user: str) -> Settings:
        password = SecretStr(secrets.token_hex(16))
        return admin.model_copy(update={"db_user": user, "db_password": password})

    database = TestDatabase(
        admin=admin,
        migrator=account("mrp_test_migrator"),
        app=account("mrp_test_app"),
        dispatcher=account("mrp_test_dispatcher"),
        auth=account("mrp_test_auth"),
    )

    async def reset() -> None:
        engine = create_async_engine(database_url(admin))
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))

            async def role(name: str) -> None:
                query = text("SELECT 1 FROM pg_roles WHERE rolname = :name")
                if not await conn.scalar(query, {"name": name}):
                    await conn.execute(text(f"CREATE ROLE {name} NOLOGIN"))

            for name in ("mrp_app", "mrp_dispatcher", "mrp_auth"):
                await role(name)
            for user in (database.migrator, database.app, database.dispatcher, database.auth):
                await role(user.db_user)
                password = user.db_password.get_secret_value()
                await conn.execute(text(f"ALTER ROLE {user.db_user} LOGIN PASSWORD '{password}'"))
            await conn.execute(text("GRANT mrp_app TO mrp_test_app"))
            await conn.execute(text("GRANT mrp_dispatcher TO mrp_test_dispatcher"))
            await conn.execute(text("GRANT mrp_auth TO mrp_test_auth"))
            await conn.execute(
                text(f'GRANT CREATE ON DATABASE "{admin.db_name}" TO mrp_test_migrator')
            )
        await engine.dispose()

    asyncio.run(reset())
    alembic(database.migrator, "upgrade", "head")
    yield database


@pytest.fixture
async def admin_engine(migrated: TestDatabase) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(database_url(migrated.admin))
    yield engine
    await engine.dispose()


@pytest.fixture
async def owner_engine(migrated: TestDatabase) -> AsyncIterator[AsyncEngine]:
    """The account that runs migrations and owns the tables."""
    engine = create_async_engine(database_url(migrated.migrator))
    yield engine
    await engine.dispose()


@pytest.fixture
async def clean(admin_engine: AsyncEngine) -> None:
    async with admin_engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE mrp.tenant, mrp.job, mrp.app_user, mrp.operator, mrp.auth_attempt CASCADE"
            )
        )


@pytest.fixture
async def db(migrated: TestDatabase, clean: None) -> AsyncIterator[async_sessionmaker]:
    """Sessions of the backend, over empty tables."""
    engine = create_engine(migrated.app)
    yield create_sessionmaker(engine)
    await engine.dispose()


@pytest.fixture
async def queue(migrated: TestDatabase, clean: None) -> AsyncIterator[async_sessionmaker]:
    """Sessions of the worker's dispatcher account, which claims the jobs of all companies."""
    engine = create_engine(migrated.dispatcher)
    yield create_sessionmaker(engine)
    await engine.dispose()


@dataclass(frozen=True)
class Companies:
    a: uuid.UUID
    b: uuid.UUID


@pytest.fixture
async def companies(clean: None, admin_engine: AsyncEngine) -> Companies:
    async with admin_engine.begin() as conn:
        sql = text("INSERT INTO mrp.tenant (name) VALUES (:name) RETURNING id")
        ids = [await conn.scalar(sql, {"name": name}) for name in ("测试公司", "Company B")]
    return Companies(*ids)


@pytest.fixture
async def demo(
    companies: Companies, owner_engine: AsyncEngine, db: async_sessionmaker
) -> AsyncIterator[Companies]:
    """Two sample business tables: company A has 2 items, company B has 3."""
    tables = [DemoItem.__table__, DemoLine.__table__]
    async with owner_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=tables)
        for table in tables:
            for statement in protect_table(table.name):
                await conn.execute(text(statement))
    try:
        for company, count in ((companies.a, 2), (companies.b, 3)):
            with company_scope(company):
                async with db.begin() as session:
                    session.add_all(DemoItem(number=f"PO-{n:04}") for n in range(1, count + 1))
        yield companies
    finally:
        async with owner_engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all, tables=tables)
