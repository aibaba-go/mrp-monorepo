"""SQL of the platform module; always as mrp_auth."""

import uuid
from collections.abc import Sequence

from sqlalchemy import Row, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.credentials import hash_token, new_token
from app.core.tenant_tables import Tenant
from app.modules.identity import service as identity
from app.modules.platform.models import TICKET_LIFE, Operator, SupportVisit


async def operator_by_username(db: AsyncSession, username: str) -> Operator | None:
    statement = select(Operator).where(Operator.username == username)
    return (await db.execute(statement)).scalar_one_or_none()


async def operator_by_id(db: AsyncSession, operator_id: uuid.UUID) -> Operator:
    return (await db.execute(select(Operator).where(Operator.id == operator_id))).scalar_one()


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


async def visited_company(db: AsyncSession, visit_id: uuid.UUID) -> uuid.UUID | None:
    """None while only the link exists: a ticket is no session."""
    statement = select(SupportVisit.tenant_id).where(
        SupportVisit.id == visit_id, SupportVisit.started_at.is_not(None)
    )
    return (await db.execute(statement)).scalar_one_or_none()


async def list_companies(db: AsyncSession) -> Sequence[Row[Tenant, bool]]:
    """Newest first, and whether an administrator has joined."""
    joined = exists(identity.administrators_of(Tenant.id)).label("joined")
    statement = select(Tenant, joined).order_by(Tenant.created_at.desc(), Tenant.id)
    return (await db.execute(statement)).all()


async def company_by_id(db: AsyncSession, tenant_id: uuid.UUID) -> Tenant | None:
    return (await db.execute(select(Tenant).where(Tenant.id == tenant_id))).scalar_one_or_none()
