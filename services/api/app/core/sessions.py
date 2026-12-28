"""Sign-in sessions of customers and of platform operators (BR-IAM-003).

Both work the same and are kept in separate tables, so a session of one kind can never be used
as the other. Every time comparison uses the database clock.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import (
    ColumnElement,
    DateTime,
    LargeBinary,
    Uuid,
    delete,
    func,
    not_,
    or_,
    select,
    update,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.credentials import hash_token, new_token

MAX_AGE = timedelta(hours=12)
# The time of the last activity is written at most this often, not with every request.
TOUCH_INTERVAL = timedelta(seconds=30)


class SessionMixin:
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=func.uuidv7())
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


@dataclass(frozen=True)
class Sessions:
    """One kind of session: its table with the column `owner_id`, and its idle time."""

    model: Any
    idle: timedelta

    @property
    def expired(self) -> ColumnElement[bool]:
        model = self.model
        return or_(
            model.last_seen_at <= func.now() - self.idle, model.created_at <= func.now() - MAX_AGE
        )

    async def start(self, db: AsyncSession, owner_id: uuid.UUID) -> str:
        """The secret for the cookie. Also removes this person's sessions that have ended."""
        model = self.model
        await db.execute(
            delete(model)
            .where(model.owner_id == owner_id, self.expired)
            .execution_options(synchronize_session=False)
        )
        token, token_hash = new_token()
        db.add(model(owner_id=owner_id, token_hash=token_hash))
        await db.flush()
        return token

    async def find(
        self, db: AsyncSession, token: str, *only: ColumnElement[bool]
    ) -> tuple[uuid.UUID, uuid.UUID] | None:
        """(session, owner) of a valid session, whose idle time starts again. `only`: further
        conditions."""
        model = self.model
        row = (
            await db.execute(
                select(
                    model.id,
                    model.owner_id,
                    (model.last_seen_at < func.now() - TOUCH_INTERVAL).label("stale"),
                ).where(
                    model.token_hash == hash_token(token),
                    not_(self.expired),
                    *only,
                )
            )
        ).one_or_none()
        if row is None:
            return None
        if row.stale:
            await db.execute(
                update(model)
                .where(model.id == row.id)
                .values(last_seen_at=func.now())
                .execution_options(synchronize_session=False)
            )
        return row.id, row.owner_id

    async def end(self, db: AsyncSession, token: str) -> uuid.UUID | None:
        """Its owner, also when it was idle for too long. None when it is gone already, e.g.
        through a second request at the same moment."""
        model = self.model
        mine = model.token_hash == hash_token(token)
        return (await db.execute(delete(model).where(mine).returning(model.owner_id))).scalar()

    async def end_all(
        self, db: AsyncSession, owner_id: uuid.UUID, *, keep: uuid.UUID | None = None
    ) -> None:
        statement = delete(self.model).where(self.model.owner_id == owner_id)
        if keep is not None:
            statement = statement.where(self.model.id != keep)
        await db.execute(statement.execution_options(synchronize_session=False))
