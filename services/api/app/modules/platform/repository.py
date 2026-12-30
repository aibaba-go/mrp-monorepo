"""SQL of the platform module; always as mrp_auth."""

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import ColumnElement, Row, delete, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.checks import has_differences
from app.core.credentials import hash_token, new_token
from app.core.tenant_tables import Tenant
from app.modules.identity import service as identity
from app.modules.platform.models import TICKET_LIFE, Operator, OperatorSession, SupportVisit


async def operator_by_username(
    db: AsyncSession, username: str, *, lock: bool = False
) -> Operator | None:
    statement = select(Operator).where(Operator.username == username)
    if lock:
        statement = statement.with_for_update()
    return (await db.execute(statement)).scalar_one_or_none()


async def operator_by_id(db: AsyncSession, operator_id: uuid.UUID) -> Operator:
    return (await db.execute(select(Operator).where(Operator.id == operator_id))).scalar_one()


async def lock_operator(db: AsyncSession, operator_id: uuid.UUID) -> None:
    """New visits of an operator, and what ends all of them, wait for each other here."""
    await db.execute(select(Operator.id).where(Operator.id == operator_id).with_for_update())


async def still_signed_in(db: AsyncSession, session_id: uuid.UUID) -> bool:
    statement = select(OperatorSession.id).where(OperatorSession.id == session_id)
    return (await db.execute(statement)).first() is not None


async def start_visit(db: AsyncSession, ticket: str) -> tuple[SupportVisit, str] | None:
    """Uses up the ticket of a link: (visit, secret of the cookie)."""
    statement = (
        select(SupportVisit)
        .where(
            SupportVisit.token_hash == hash_token(ticket),
            SupportVisit.started_at.is_(None),
            SupportVisit.created_at > func.now() - TICKET_LIFE,
        )
        .with_for_update()
    )
    visit = (await db.execute(statement)).scalar_one_or_none()
    if visit is None:
        return None
    token, visit.token_hash = new_token()
    visit.started_at = visit.last_seen_at = (await db.execute(select(func.now()))).scalar_one()
    return visit, token


async def delete_visits(
    db: AsyncSession, *which: ColumnElement[bool]
) -> Sequence[Row[uuid.UUID, uuid.UUID, datetime | None, datetime]]:
    """(operator, company, start or None for an unused link, last action) of each."""
    v = SupportVisit
    statement = delete(v).where(*which)
    found = await db.execute(
        statement.returning(v.owner_id, v.tenant_id, v.started_at, v.last_seen_at)
    )
    return found.all()


async def list_companies(db: AsyncSession) -> Sequence[Row[Tenant, bool, bool]]:
    """Newest first; whether an administrator has joined, and whether the last check of the stock
    has found differences."""
    joined = exists(identity.administrators_of(Tenant.id)).label("joined")
    differs = has_differences(Tenant.id).label("stock_differs")
    statement = select(Tenant, joined, differs).order_by(Tenant.created_at.desc(), Tenant.id)
    return (await db.execute(statement)).all()


async def company_by_id(db: AsyncSession, tenant_id: uuid.UUID) -> Tenant | None:
    return (await db.execute(select(Tenant).where(Tenant.id == tenant_id))).scalar_one_or_none()
