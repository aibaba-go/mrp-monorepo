"""The action log: who changed what, written in the transaction of the change (FR-IAM-14).

A use case calls `record` once for what it did. When a transaction changes a business table
without that, its commit fails, so a forgotten record is found by the first test.
"""

import uuid
from collections.abc import Mapping
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import DateTime, Index, Text, Uuid, event, func, insert, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, ORMExecuteState, SessionTransaction, mapped_column

from app.core.actor import Actor, actor_var, ip_var
from app.core.db import Base, CompanySession
from app.core.permissions import RecordKind
from app.core.request_context import request_id_var
from app.core.tenant_tables import TenantMixin

type Action = Literal[
    "create",
    "update",
    "delete",
    "restore",
    "status",
    "sign_in",
    "sign_out",
    "password",
    "password_link",
    "visit",
    "visit_end",
]
# Field: (old, new), or None for "changed" where the values must not be seen (BR-GEN-016).
type Changes = Mapping[str, tuple[Any, Any] | None]


class ActionLog(TenantMixin, Base):
    """Rows are only added: the database accounts have no right to change or delete them."""

    __tablename__ = "action_log"
    __table_args__ = (
        Index("ix_action_log_newest", "tenant_id", "id"),
        Index("ix_action_log_record", "tenant_id", "record_kind", "record_id", "id"),
        Index("ix_action_log_actor", "tenant_id", "actor_id", "id"),
    )
    needs_record = False

    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    actor_kind: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    actor_name: Mapped[str | None] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    record_kind: Mapped[str] = mapped_column(Text)
    record_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    record_name: Mapped[str] = mapped_column(Text)
    changes: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    ip: Mapped[str | None] = mapped_column(Text)
    request_id: Mapped[str | None] = mapped_column(Text)


async def record(
    db: AsyncSession,
    action: Action,
    kind: RecordKind,
    record_id: uuid.UUID,
    name: str,
    changes: Changes | None = None,
    *,
    actor: Actor | None = None,
    tenant_id: uuid.UUID | None = None,
) -> None:
    """`actor` and `tenant_id` only outside of a company, e.g. while signing in."""
    actor = actor or actor_var.get()
    values: dict[str, Any] = {
        "actor_kind": actor.kind,
        "actor_id": actor.id,
        "actor_name": actor.name,
        "action": action,
        "record_kind": kind,
        "record_id": record_id,
        "record_name": name,
        "changes": {k: v and list(v) for k, v in changes.items()} if changes else None,
        "ip": ip_var.get(),
        "request_id": request_id_var.get() or None,
    }
    if tenant_id is not None:
        values["tenant_id"] = tenant_id
    await db.flush()
    # inline: reads nothing back, as mrp_auth may add rows but not read them
    await db.execute(insert(ActionLog.__table__).values(values).inline())  # type: ignore[arg-type]
    db.sync_session.info["recorded"] = True


def changed(before: Mapping[str, Any], after: Mapping[str, Any]) -> Changes:
    """The fields that differ, with both values."""
    return {key: (before[key], after[key]) for key in after if before[key] != after[key]}


async def last_change(
    db: AsyncSession, kind: str, record_id: uuid.UUID
) -> tuple[str, str | None, datetime] | None:
    """(kind of actor, name, when) of the newest entry about a record."""
    statement = (
        select(ActionLog.actor_kind, ActionLog.actor_name, ActionLog.at)
        .where(ActionLog.record_kind == kind, ActionLog.record_id == record_id)
        .order_by(ActionLog.id.desc())
        .limit(1)
    )
    row = (await db.execute(statement)).first()
    return (row[0], row[1], row[2]) if row else None


# ---- the check at the end of each transaction


@event.listens_for(CompanySession, "after_transaction_end")
def _forget(session: CompanySession, transaction: SessionTransaction) -> None:
    if transaction.parent is None:  # not a savepoint
        session.info.pop("recorded", None)
        session.info.pop("changed_table", None)


@event.listens_for(CompanySession, "after_flush")
def _notice(session: CompanySession, _context: Any) -> None:
    touched = [
        *session.new,
        *session.deleted,
        *(o for o in session.dirty if session.is_modified(o)),
    ]
    for obj in touched:
        if getattr(obj, "needs_record", False):
            session.info["changed_table"] = obj.__tablename__


@event.listens_for(CompanySession, "do_orm_execute")
def _notice_bulk(state: ORMExecuteState) -> None:
    """UPDATE, DELETE and INSERT statements, which no flush shows."""
    if state.is_select or state.bind_mapper is None:
        return
    if getattr(state.bind_mapper.class_, "needs_record", False):
        state.session.info["changed_table"] = state.bind_mapper.class_.__tablename__


@event.listens_for(CompanySession, "before_commit")
def _require(session: CompanySession) -> None:
    session.flush()
    table = session.info.get("changed_table")
    if table and not session.info.get("recorded"):
        raise RuntimeError(f"{table} was changed without an entry in the action log")
