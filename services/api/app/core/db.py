"""Database engine, sessions and connectivity probe (PostgreSQL, schema `mrp`).

Two rules of the company isolation live here: every transaction gets the current company
(FR-PLAT-14), and an account that could bypass row-level security is refused (FR-PLAT-17).
"""

import asyncio
import logging
from typing import Any

from sqlalchemy import MetaData, event, text
from sqlalchemy.engine import URL, Connection
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Session

from app.config import Settings
from app.core.tenancy import current_tenant

logger = logging.getLogger("app.db")

SCHEMA = "mrp"


class Base(DeclarativeBase):
    metadata = MetaData(
        schema=SCHEMA,
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s",
            "pk": "pk_%(table_name)s",
        },
    )


def database_url(settings: Settings) -> URL:
    return URL.create(
        "postgresql+asyncpg",
        username=settings.db_user,
        password=settings.db_password.get_secret_value(),
        host=settings.db_host,
        port=settings.db_port,
        database=settings.db_name,
    )


class DatabaseAccountError(RuntimeError):
    """The database account could bypass the isolation of companies."""


# Any role the account is, or may switch to. The schema and its tables have the same owner.
_TOO_POWERFUL = f"""
SELECT session_user, EXISTS (
  SELECT FROM pg_roles r
  WHERE pg_has_role(session_user, r.oid, 'MEMBER') AND (
    r.rolsuper OR r.rolbypassrls
    OR EXISTS (SELECT FROM pg_namespace n WHERE n.nspname = '{SCHEMA}' AND n.nspowner = r.oid)
    OR EXISTS (SELECT FROM pg_class c
               WHERE c.relnamespace = to_regnamespace('{SCHEMA}') AND c.relowner = r.oid)))
"""


def _refuse_powerful_account(connection: Any, _record: Any) -> None:
    cursor = connection.cursor()
    cursor.execute(_TOO_POWERFUL)
    user, too_powerful = cursor.fetchone()
    cursor.close()
    connection.rollback()
    if too_powerful:
        connection.close()
        raise DatabaseAccountError(
            f"database account {user} has too many rights: it could bypass the isolation of "
            "companies. Use the runtime account, not the administrator or migration account"
        )


def create_engine(
    settings: Settings, *, pool_size: int = 5, check_account: bool = True
) -> AsyncEngine:
    """`check_account=False` is for migrations only. The check runs on every new connection, so
    it also holds when the database was not reachable at startup."""
    engine = create_async_engine(
        database_url(settings),
        pool_size=pool_size,
        pool_pre_ping=True,
        hide_parameters=True,  # statement values (names, prices) must not reach the logs
        connect_args={"timeout": 3},
    )
    if check_account:
        event.listen(engine.sync_engine, "connect", _refuse_powerful_account)
    return engine


def broken_constraint(error: IntegrityError) -> str | None:
    """The name of the constraint that a statement has violated."""
    cause = error.orig.__cause__ if error.orig else None
    return getattr(cause, "constraint_name", None)


class CompanySession(Session):
    """A session whose every transaction belongs to the current company."""


@event.listens_for(CompanySession, "after_begin")
def _set_company(_session: Session, _transaction: Any, connection: Connection) -> None:
    # Local to the transaction, so nothing stays on a pooled connection. Must run for each
    # transaction: after a commit or rollback the setting is gone.
    tenant_id = current_tenant()
    if tenant_id is not None:
        connection.execute(
            text("SELECT set_config('app.tenant_id', :id, true)"), {"id": str(tenant_id)}
        )


def create_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, sync_session_class=CompanySession)


async def verify_account(engine: AsyncEngine) -> None:
    """At startup: raises DatabaseAccountError. A database that is down does not stop the
    process; it becomes ready when the database returns."""
    try:
        async with engine.connect():
            pass
    except DatabaseAccountError:
        raise
    except Exception as exc:
        logger.warning("database account not checked yet: %s", type(exc).__name__)


async def check_database(engine: AsyncEngine | None, timeout: float = 3.0) -> bool:
    """One `SELECT 1` bounded by `timeout`; logs only the exception type, never its text."""
    if engine is None:
        return False

    async def probe() -> None:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    try:
        await asyncio.wait_for(probe(), timeout=timeout)
        return True
    except Exception as exc:  # any failure means "database unavailable"
        logger.warning("database check failed: %s", type(exc).__name__)
        return False
