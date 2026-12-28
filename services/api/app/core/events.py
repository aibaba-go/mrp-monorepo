"""Telling other modules that something was saved (FR-PLAT-22).

`publish` puts one job for each subscriber into the caller's transaction, so an event exists
exactly when its change was saved, and one subscriber that fails does not hold up the others.
Events arrive in no particular order: a subscriber reads the present state of the record.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.jobs import service as jobs
from app.core.jobs.registry import JobContext, JobRegistry
from app.core.once import EVENT_LIFE, first_time

# Runs in one transaction together with the mark that it was done, so repeats have no effect.
type Subscriber = Callable[[AsyncSession, dict[str, Any]], Awaitable[None]]


@dataclass
class Events:
    subscribers: dict[str, dict[str, Subscriber]] = field(
        default_factory=dict[str, dict[str, Subscriber]]
    )

    def subscribe(self, event: str, name: str, subscriber: Subscriber) -> None:
        """`name` identifies waiting jobs, so it must not change later."""
        known = self.subscribers.setdefault(event, {})
        if name in known:
            raise ValueError(f"{name} subscribes to {event} twice")
        known[name] = subscriber

    async def publish(self, db: AsyncSession, event: str, payload: dict[str, Any]) -> None:
        """The payload has only IDs, like that of every job."""
        for name in self.subscribers.get(event, {}):
            await jobs.enqueue(db, _job_kind(event, name), payload)

    def register_jobs(self, registry: JobRegistry) -> None:
        for event, known in self.subscribers.items():
            for name, subscriber in known.items():
                registry.register(_job_kind(event, name), _as_job(subscriber))


def _job_kind(event: str, name: str) -> str:
    return f"event:{event}:{name}"


def _as_job(subscriber: Subscriber) -> Callable[[JobContext], Awaitable[None]]:
    async def run(context: JobContext) -> None:
        async with context.sessionmaker.begin() as db:
            if await first_time(db, "event", context.job_id, EVENT_LIFE):
                await subscriber(db, context.payload)

    return run


# The product's events. Modules subscribe in workers/registry.py, which the API loads as well.
EVENTS = Events()
