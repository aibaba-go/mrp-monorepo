"""Sign-in sessions of customers and of platform operators (BR-IAM-003).

Both work the same and are kept in separate tables, so a session of one kind can never be used
as the other. Every time comparison uses the database clock.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import DateTime, LargeBinary, Uuid, delete, func, or_, select, update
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

    async def start(self, db: AsyncSession, owner_id: uuid.UUID, **values: Any) -> str:
        """The secret for the cookie; `values` are further columns. Also removes this person's
        sessions that have ended."""
        model = self.model
        ended = or_(
            model.last_seen_at <= func.now() - self.idle, model.created_at <= func.now() - MAX_AGE
        )
        await db.execute(
            delete(model)
            .where(model.owner_id == owner_id, ended)
            .execution_options(synchronize_session=False)
        )
        token, token_hash = new_token()
        db.add(model(owner_id=owner_id, token_hash=token_hash, **values))
        await db.flush()
        return token

    async def find(self, db: AsyncSession, token: str) -> tuple[uuid.UUID, uuid.UUID] | None:
        """(session, owner) of a valid session, whose idle time starts again."""
        model = self.model
        row = (
            await db.execute(
                select(
                    model.id,
                    model.owner_id,
                    (model.last_seen_at < func.now() - TOUCH_INTERVAL).label("stale"),
                ).where(
                    model.token_hash == hash_token(token),
                    model.last_seen_at > func.now() - self.idle,
                    model.created_at > func.now() - MAX_AGE,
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

    async def end(self, db: AsyncSession, token: str) -> bool:
        """False when it had ended before, e.g. through a second request at the same moment."""
        model = self.model
        statement = delete(model).where(model.token_hash == hash_token(token)).returning(model.id)
        return (await db.execute(statement)).first() is not None

    async def end_all(
        self, db: AsyncSession, owner_id: uuid.UUID, *, keep: uuid.UUID | None = None
    ) -> None:
        statement = delete(self.model).where(self.model.owner_id == owner_id)
        if keep is not None:
            statement = statement.where(self.model.id != keep)
        await db.execute(statement.execution_options(synchronize_session=False))
