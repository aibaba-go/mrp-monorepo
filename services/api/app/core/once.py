"""Doing something once although it is asked for twice: submissions of a page (FR-PLAT-21) and
events (FR-PLAT-22).

The mark is a row in the transaction of the work itself: either both are there or neither. A
second transaction with the same key waits in the database until the first one has ended.
"""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy import (
    DateTime,
    Index,
    LargeBinary,
    Text,
    UniqueConstraint,
    Uuid,
    and_,
    delete,
    func,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.access import Principal, someone
from app.core.db import Base
from app.core.errors import AppError
from app.core.tenant_tables import TenantMixin

SUBMISSION_LIFE = timedelta(hours=24)
EVENT_LIFE = timedelta(days=14)


class DoneOnce(TenantMixin, Base):
    __tablename__ = "done_once"
    __table_args__ = (
        UniqueConstraint("tenant_id", "scope", "key"),
        Index("ix_done_once_age", "tenant_id", "scope", "created_at"),
    )
    needs_record = False

    scope: Mapped[str] = mapped_column(Text)
    key: Mapped[uuid.UUID] = mapped_column(Uuid)
    content_hash: Mapped[bytes | None] = mapped_column(LargeBinary)
    record_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


async def first_time(
    db: AsyncSession,
    scope: str,
    key: uuid.UUID,
    keep: timedelta,
    content_hash: bytes | None = None,
) -> bool:
    """True once for each key; also forgets the old keys of this scope."""
    # Skips what another transaction is cleaning already, so nobody waits for its end; except
    # for this key itself, which must be gone when it is too old.
    old = (
        select(DoneOnce.id)
        .where(DoneOnce.scope == scope, DoneOnce.created_at < func.now() - keep)
        .with_for_update(skip_locked=True)
    )
    this = (DoneOnce.scope == scope, DoneOnce.key == key, DoneOnce.created_at < func.now() - keep)
    for expired in (DoneOnce.id.in_(old), and_(*this)):
        statement = delete(DoneOnce).where(expired)
        await db.execute(statement, execution_options={"synchronize_session": False})
    statement = (
        insert(DoneOnce)
        .values(scope=scope, key=key, content_hash=content_hash)
        .on_conflict_do_nothing(index_elements=[DoneOnce.tenant_id, DoneOnce.scope, DoneOnce.key])
        .returning(DoneOnce.id)
    )
    return (await db.execute(statement)).scalar_one_or_none() is not None


@dataclass(frozen=True)
class Submission:
    """One press of a button, however often the browser sends it."""

    user_id: uuid.UUID
    key: uuid.UUID
    content_hash: bytes
    # Imports have their own, as they can be continued later than a page sends anything again.
    kind: str = "user"
    keep: timedelta = SUBMISSION_LIFE

    @property
    def scope(self) -> str:
        return f"{self.kind}:{self.user_id}"


async def submission(
    request: Request,
    principal: Annotated[Principal, Depends(someone)],
    idempotency_key: Annotated[uuid.UUID | None, Header()] = None,
) -> Submission:
    """For every endpoint that creates business data."""
    if idempotency_key is None:
        raise AppError(400, "submission_required", "error.submission_required")
    content = f"{request.method} {request.url.path}\n".encode() + await request.body()
    return Submission(principal.user_id, idempotency_key, hashlib.sha256(content).digest())


async def earlier_result(db: AsyncSession, sent: Submission) -> uuid.UUID | None:
    """The record that this submission has created before. None: do it now, then `remember`."""
    if await first_time(db, sent.scope, sent.key, sent.keep, sent.content_hash):
        return None
    mine = (DoneOnce.scope == sent.scope, DoneOnce.key == sent.key)
    row = (await db.execute(select(DoneOnce.content_hash, DoneOnce.record_id).where(*mine))).one()
    if row.content_hash != sent.content_hash:
        raise AppError(409, "submission_reused", "error.submission_reused")
    return row.record_id


async def remember(db: AsyncSession, sent: Submission, record_id: uuid.UUID) -> None:
    mine = (DoneOnce.scope == sent.scope, DoneOnce.key == sent.key)
    statement = update(DoneOnce).where(*mine).values(record_id=record_id)
    await db.execute(statement, execution_options={"synchronize_session": False})
