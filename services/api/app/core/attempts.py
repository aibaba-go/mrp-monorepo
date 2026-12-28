"""Limits on repeated attempts, counted together by all instances (BR-IAM-002).

An attempt is written down as a failure before the password is checked and taken back after a
success, so many requests at the same moment cannot get past the limit.
"""

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import ARRAY, DateTime, LargeBinary, delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

WINDOW = timedelta(minutes=15)


class AuthAttempt(Base):
    __tablename__ = "auth_attempt"

    # A hash, so the table is not a list of email addresses.
    key_hash: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    failed_at: Mapped[list[datetime]] = mapped_column(ARRAY(DateTime(timezone=True)))


@dataclass(frozen=True)
class AttemptKey:
    kind: str
    value: str
    limit: int

    @property
    def hash(self) -> bytes:
        return hashlib.sha256(f"{self.kind}:{self.value}".encode()).digest()


def account_key(email: str) -> AttemptKey:
    return AttemptKey("account", email, 5)


def operator_key(username: str) -> AttemptKey:
    return AttemptKey("operator", username, 5)


def address_key(ip: str) -> AttemptKey:
    return AttemptKey("address", ip, 30)


def reset_mail_key(email: str) -> AttemptKey:
    return AttemptKey("reset-mail", email, 3)


def is_blocked(failures: list[datetime], limit: int, now: datetime) -> bool:
    """`limit` failures within 15 minutes; then 15 minutes from the last one."""
    if len(failures) < limit:
        return False
    last = failures[-1]
    return last - failures[-limit] <= WINDOW and now < last + WINDOW


async def reserve(db: AsyncSession, keys: Iterable[AttemptKey]) -> datetime | None:
    """Count one attempt for every key; None when one of them has to wait. The caller commits
    before the slow password check."""
    await _forget_old(db)
    found: list[tuple[AttemptKey, list[datetime]]] = []
    for key in sorted(keys, key=lambda k: k.hash):  # one order, so requests cannot deadlock
        await db.execute(
            insert(AuthAttempt).values(key_hash=key.hash, failed_at=[]).on_conflict_do_nothing()
        )
        row = select(AuthAttempt.failed_at).where(AuthAttempt.key_hash == key.hash)
        found.append((key, (await db.execute(row.with_for_update())).scalar_one()))
    now = (
        await db.execute(select(func.clock_timestamp(type_=DateTime(timezone=True))))
    ).scalar_one()
    if any(is_blocked(failures, key.limit, now) for key, failures in found):
        return None
    for key, failures in found:
        await db.execute(
            update(AuthAttempt)
            .where(AuthAttempt.key_hash == key.hash)
            .values(failed_at=[*failures, now][-key.limit :])
        )
    return now


async def take_back(db: AsyncSession, key: AttemptKey, reserved: datetime) -> None:
    """The attempt was not a failure; earlier failures stay."""
    await db.execute(
        update(AuthAttempt)
        .where(AuthAttempt.key_hash == key.hash)
        .values(failed_at=func.array_remove(AuthAttempt.failed_at, reserved))
    )


async def clear(db: AsyncSession, key: AttemptKey) -> None:
    await db.execute(delete(AuthAttempt).where(AuthAttempt.key_hash == key.hash))


async def _forget_old(db: AsyncSession) -> None:
    """A few old rows each time, never waiting for another request."""
    last = "coalesce(failed_at[cardinality(failed_at)], '-infinity')"
    old = (
        select(AuthAttempt.key_hash)
        .where(text(f"{last} < now() - interval '1 day'"))
        .limit(20)
        .with_for_update(skip_locked=True)
    )
    await db.execute(
        delete(AuthAttempt)
        .where(AuthAttempt.key_hash.in_(old))
        .execution_options(synchronize_session=False)
    )
