"""Accounts of the platform's own staff, apart from customer accounts (FR-ADM-01)."""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.sessions import SessionMixin, Sessions


class Operator(Base):
    __tablename__ = "operator"
    __table_args__ = (CheckConstraint("username = lower(username)", name="username"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=func.uuidv7())
    username: Mapped[str] = mapped_column(Text, unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OperatorSession(SessionMixin, Base):
    __tablename__ = "operator_session"

    owner_id: Mapped[uuid.UUID] = mapped_column(
        "operator_id", ForeignKey(Operator.id, ondelete="CASCADE"), index=True
    )


OPERATOR_SESSIONS = Sessions(OperatorSession, idle=timedelta(minutes=30))
