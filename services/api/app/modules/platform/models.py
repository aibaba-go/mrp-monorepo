"""Accounts of the platform's own staff, apart from customer accounts (FR-ADM-01)."""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.sessions import SessionMixin, Sessions
from app.core.tenant_tables import Tenant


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


class SupportVisit(SessionMixin, Base):
    """An operator at work in one customer's company (FR-ADM-08). Until `started_at` its secret is
    the ticket of a link; then the one of the office cookie."""

    __tablename__ = "support_visit"

    owner_id: Mapped[uuid.UUID] = mapped_column(
        "operator_id", ForeignKey(Operator.id, ondelete="CASCADE"), index=True
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(Tenant.id))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


SUPPORT_VISITS = Sessions(SupportVisit, idle=timedelta(minutes=30))
TICKET_LIFE = timedelta(seconds=60)
OPERATOR_SESSIONS = Sessions(OperatorSession, idle=timedelta(minutes=30))
