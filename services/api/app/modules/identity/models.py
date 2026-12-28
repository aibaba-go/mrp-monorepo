"""People, their sessions, and their place in companies (FR-IAM)."""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.sessions import SessionMixin, Sessions
from app.core.tenant_tables import TenantMixin
from app.core.versions import VersionMixin


class AppUser(Base):
    """A person, in no, one or several companies. The email is kept in lower case."""

    __tablename__ = "app_user"
    __table_args__ = (
        CheckConstraint("email = lower(email)", name="email"),
        CheckConstraint("locale IN ('th', 'en', 'zh')", name="locale"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=func.uuidv7())
    email: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)
    locale: Mapped[str] = mapped_column(Text, server_default="th")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class UserSession(SessionMixin, Base):
    __tablename__ = "user_session"

    owner_id: Mapped[uuid.UUID] = mapped_column(
        "user_id", ForeignKey(AppUser.id, ondelete="CASCADE"), index=True
    )


class PasswordReset(Base):
    """An unused link; it is deleted when it is used."""

    __tablename__ = "password_reset"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=func.uuidv7())
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(AppUser.id, ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


# Begins the label of a preset role without an own name; no other name may begin with it.
PRESET_LABEL = "preset:"


class Role(VersionMixin, TenantMixin, Base):
    __tablename__ = "role"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name"),
        UniqueConstraint("tenant_id", "preset"),
        CheckConstraint("name IS NOT NULL OR preset IS NOT NULL", name="name"),
        Index(
            "uq_role_administrator",
            "tenant_id",
            unique=True,
            postgresql_where=text("is_administrator"),
        ),
    )

    # A preset role has no name until somebody renames it: the page shows it in the language
    # of the reader.
    name: Mapped[str | None] = mapped_column(Text)
    preset: Mapped[str | None] = mapped_column(Text)
    is_administrator: Mapped[bool] = mapped_column(server_default=text("false"))
    permissions: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'"))

    @property
    def label(self) -> str:
        """Its name in the action log, where a page translates the preset ones."""
        return self.name or PRESET_LABEL + str(self.preset)


class Membership(TenantMixin, Base):
    __tablename__ = "membership"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "role_id"], ["mrp.role.tenant_id", "mrp.role.id"]),
        UniqueConstraint("tenant_id", "user_id"),
        CheckConstraint("status IN ('active', 'inactive')", name="status"),
        Index("ix_membership_user_id", "user_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(AppUser.id))
    role_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(Text, server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Invitation(TenantMixin, Base):
    """An open invitation; it is deleted when it is accepted or taken back."""

    __tablename__ = "invitation"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "role_id"], ["mrp.role.tenant_id", "mrp.role.id"]),
        UniqueConstraint("tenant_id", "email"),
        CheckConstraint("email = lower(email)", name="email"),
        Index("ix_invitation_token_hash", "token_hash"),
    )

    email: Mapped[str] = mapped_column(Text)
    role_id: Mapped[uuid.UUID]
    token_hash: Mapped[bytes] = mapped_column(LargeBinary)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


USER_SESSIONS = Sessions(UserSession, idle=timedelta(hours=8))
