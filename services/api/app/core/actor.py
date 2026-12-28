"""Who is behind a request, for the action log. Set by `core/access.py` once the person is known;
a background job has nobody behind it and counts as the system."""

import uuid
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Literal

type ActorKind = Literal["member", "operator", "system"]


@dataclass(frozen=True)
class Actor:
    kind: ActorKind
    id: uuid.UUID | None = None
    # As it is now: the log keeps showing it after the person has left (AC-IAM-70).
    name: str | None = None


SYSTEM = Actor("system")

actor_var: ContextVar[Actor] = ContextVar("actor", default=SYSTEM)
# Set by RequestIdMiddleware from the address that Caddy reports.
ip_var: ContextVar[str | None] = ContextVar("ip", default=None)
