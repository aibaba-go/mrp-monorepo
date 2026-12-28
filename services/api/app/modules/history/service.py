"""Reading the action log (FR-IAM-22). It is written by `core/action_log.py`."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.access import Access
from app.core.action_log import ActionLog
from app.core.lists import ListQuery, read_page
from app.core.permissions import RECORD_KINDS

type Database = async_sessionmaker[AsyncSession]

ZONE = ZoneInfo("Asia/Bangkok")  # until a company can choose its own


@dataclass(frozen=True)
class LogFilter:
    # an ID of a person, "operator" or "system"
    actor: str | None = None
    action: str | None = None
    kind: str | None = None
    since: date | None = None
    until: date | None = None


def _visible_kinds(reader: Access) -> list[str]:
    """The log shows old and new values, so it needs the right to see such records as well."""
    return [k for k, resource in RECORD_KINDS.items() if f"{resource}:read" in reader.permissions]


def _start_of(day: date) -> datetime:
    return datetime.combine(day, time(), ZONE)


async def read_log(
    database: Database, reader: Access, query: ListQuery, wanted: LogFilter
) -> tuple[Sequence[ActionLog], int, bool]:
    statement = select(ActionLog).where(ActionLog.record_kind.in_(_visible_kinds(reader)))
    if wanted.actor in ("operator", "system"):
        statement = statement.where(ActionLog.actor_kind == wanted.actor)
    elif wanted.actor is not None:
        statement = statement.where(
            ActionLog.actor_kind == "member", ActionLog.actor_id == _id_or_nobody(wanted.actor)
        )
    if wanted.action is not None:
        statement = statement.where(ActionLog.action == wanted.action)
    if wanted.kind is not None:
        statement = statement.where(ActionLog.record_kind == wanted.kind)
    if wanted.since is not None:
        statement = statement.where(ActionLog.at >= _start_of(wanted.since))
    if wanted.until is not None:
        statement = statement.where(ActionLog.at < _start_of(wanted.until + timedelta(days=1)))
    async with database.begin() as db:
        rows, total, more = await read_page(
            db,
            statement,
            query,
            sortable={"at": ActionLog.id},  # made in the order of time
            default_sort="-at",
            searched=[ActionLog.record_name],
            row_id=ActionLog.id,
        )
    return [row[0] for row in rows], total, more


def _id_or_nobody(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError:
        return uuid.UUID(int=0)


# Jumps in the index from one person to the next. With DISTINCT, a million entries took 800 ms.
_PEOPLE = text("""
WITH RECURSIVE person (id) AS (
  (SELECT actor_id FROM mrp.action_log WHERE actor_id IS NOT NULL ORDER BY actor_id LIMIT 1)
  UNION ALL
  SELECT (SELECT actor_id FROM mrp.action_log WHERE actor_id > person.id ORDER BY actor_id LIMIT 1)
  FROM person WHERE person.id IS NOT NULL
)
SELECT person.id AS actor_id, newest.actor_name
FROM person CROSS JOIN LATERAL (
  SELECT actor_name FROM mrp.action_log
  WHERE actor_id = person.id AND actor_kind = 'member' AND record_kind = ANY (:kinds)
  ORDER BY action_log.id DESC LIMIT 1
) AS newest
ORDER BY lower(newest.actor_name)
""")


async def people(database: Database, reader: Access) -> Sequence[Any]:
    """(ID, latest name) of everybody in the log that the reader sees, also of former members."""
    async with database.begin() as db:
        return (await db.execute(_PEOPLE, {"kinds": _visible_kinds(reader)})).all()
