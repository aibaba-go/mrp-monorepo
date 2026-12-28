"""SQL of the platform module; always as mrp_auth."""

import uuid
from collections.abc import Sequence

from sqlalchemy import Row, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant_tables import Tenant
from app.modules.identity import service as identity
from app.modules.platform.models import Operator


async def operator_by_username(db: AsyncSession, username: str) -> Operator | None:
    statement = select(Operator).where(Operator.username == username)
    return (await db.execute(statement)).scalar_one_or_none()


async def operator_by_id(db: AsyncSession, operator_id: uuid.UUID) -> Operator:
    return (await db.execute(select(Operator).where(Operator.id == operator_id))).scalar_one()


async def list_companies(db: AsyncSession) -> Sequence[Row[Tenant, bool]]:
    """Newest first, and whether an administrator has joined."""
    joined = exists(identity.administrators_of(Tenant.id)).label("joined")
    statement = select(Tenant, joined).order_by(Tenant.created_at.desc(), Tenant.id)
    return (await db.execute(statement)).all()


async def company_by_id(db: AsyncSession, tenant_id: uuid.UUID) -> Tenant | None:
    return (await db.execute(select(Tenant).where(Tenant.id == tenant_id))).scalar_one_or_none()
