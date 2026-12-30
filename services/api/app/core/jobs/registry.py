"""Which job kinds exist, how to run them, and which run on a schedule."""

import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


@dataclass(frozen=True)
class JobContext:
    job_id: uuid.UUID
    payload: dict[str, Any]
    attempt: int
    sessionmaker: async_sessionmaker[AsyncSession]


# A handler opens its own transactions and must be safe to run again: a worker that froze
# past its lease can wake up after another one has taken the job. It runs in the company of the
# job; without one (a job of the platform) it cannot read any business data.
Handler = Callable[[JobContext], Awaitable[None]]


@dataclass(frozen=True)
class DailySchedule:
    kind: str
    at: time
    zone: ZoneInfo
    # One job in each active company, instead of one of the platform.
    every_company: bool = False
    spread: timedelta = timedelta(0)  # over which the companies begin

    def latest_due(self, now: datetime) -> datetime:
        """The most recent planned time that is not after `now`."""
        today = now.astimezone(self.zone).date()
        planned = datetime.combine(today, self.at, self.zone)
        if planned > now:
            planned = datetime.combine(today - timedelta(days=1), self.at, self.zone)
        return planned


@dataclass
class JobRegistry:
    handlers: dict[str, Handler] = field(default_factory=dict[str, Handler])
    schedules: list[DailySchedule] = field(default_factory=list[DailySchedule])

    def register(self, kind: str, handler: Handler) -> None:
        if kind in self.handlers:
            raise ValueError(f"job kind registered twice: {kind}")
        self.handlers[kind] = handler

    def schedule_daily(
        self,
        kind: str,
        at: time,
        zone: ZoneInfo,
        *,
        every_company: bool = False,
        spread: timedelta = timedelta(0),
    ) -> None:
        if kind not in self.handlers:
            raise ValueError(f"unknown job kind: {kind}")
        self.schedules.append(DailySchedule(kind, at, zone, every_company, spread))

    @property
    def kinds(self) -> Sequence[str]:
        return tuple(self.handlers)
