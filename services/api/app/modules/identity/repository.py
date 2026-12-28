"""SQL of the identity module.

The first part runs as mrp_auth, before a company is chosen, and names the company in every
query. The second part runs as mrp_app inside the current company, where row-level security
adds that condition.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Row, Select, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.credentials import hash_token
from app.core.tenant_tables import Tenant
from app.modules.identity.models import AppUser, Invitation, Membership, PasswordReset, Role

INVITATION_LIFE = timedelta(days=7)
RESET_LIFE = timedelta(minutes=60)

# ---- as mrp_auth: people, across companies


async def user_by_email(db: AsyncSession, email: str) -> AppUser | None:
    return (await db.execute(select(AppUser).where(AppUser.email == email))).scalar_one_or_none()


async def user_by_id(db: AsyncSession, user_id: uuid.UUID) -> AppUser:
    return (await db.execute(select(AppUser).where(AppUser.id == user_id))).scalar_one()


async def companies_of(db: AsyncSession, user_id: uuid.UUID) -> Sequence[Row[Tenant, Role]]:
    """The companies this person may open, by name."""
    statement = (
        select(Tenant, Role)
        .join(Membership, Membership.tenant_id == Tenant.id)
        .join(Role, (Role.tenant_id == Tenant.id) & (Role.id == Membership.role_id))
        .where(
            Membership.user_id == user_id,
            Membership.status == "active",
            Tenant.status == "active",
        )
        .order_by(Tenant.name, Tenant.id)
    )
    return (await db.execute(statement)).all()


async def access_of(
    db: AsyncSession, user_id: uuid.UUID, tenant_id: uuid.UUID
) -> Row[uuid.UUID, Role, str] | None:
    statement = (
        select(Membership.id, Role, AppUser.name)
        .join(AppUser, AppUser.id == Membership.user_id)
        .join(Role, (Role.tenant_id == Membership.tenant_id) & (Role.id == Membership.role_id))
        .join(Tenant, Tenant.id == Membership.tenant_id)
        .where(
            Membership.tenant_id == tenant_id,
            Membership.user_id == user_id,
            Membership.status == "active",
            Tenant.status == "active",
        )
    )
    return (await db.execute(statement)).one_or_none()


async def add_password_reset(db: AsyncSession, user_id: uuid.UUID, token_hash: bytes) -> None:
    db.add(
        PasswordReset(user_id=user_id, token_hash=token_hash, expires_at=func.now() + RESET_LIFE)
    )
    await db.flush()


async def take_password_reset(db: AsyncSession, token: str) -> uuid.UUID | None:
    """The person of a valid link. The link, and every other one of this person, is used up."""
    statement = (
        select(PasswordReset.user_id)
        .where(PasswordReset.token_hash == hash_token(token), PasswordReset.expires_at > func.now())
        .with_for_update()
    )
    user_id = (await db.execute(statement)).scalar_one_or_none()
    if user_id is not None:
        await delete_password_resets(db, user_id)
    return user_id


async def user_of_reset(db: AsyncSession, token: str) -> AppUser | None:
    statement = (
        select(AppUser)
        .join(PasswordReset, PasswordReset.user_id == AppUser.id)
        .where(PasswordReset.token_hash == hash_token(token), PasswordReset.expires_at > func.now())
    )
    return (await db.execute(statement)).scalar_one_or_none()


async def delete_password_resets(db: AsyncSession, user_id: uuid.UUID) -> None:
    await db.execute(delete(PasswordReset).where(PasswordReset.user_id == user_id))


async def invitation_by_token(
    db: AsyncSession, token: str, *, lock: bool = False
) -> Row[Invitation, str] | None:
    """(invitation, company name) while the link is valid and the company is active."""
    statement = (
        select(Invitation, Tenant.name)
        .join(Tenant, Tenant.id == Invitation.tenant_id)
        .where(
            Invitation.token_hash == hash_token(token),
            Invitation.expires_at > func.now(),
            Tenant.status == "active",
        )
    )
    if lock:
        statement = statement.with_for_update(of=Invitation)
    return (await db.execute(statement)).one_or_none()


def administrators_of(tenant_id: Any) -> Select[uuid.UUID]:
    """Memberships as administrator, also inactive ones."""
    return (
        select(Membership.id)
        .join(Role, (Role.tenant_id == Membership.tenant_id) & (Role.id == Membership.role_id))
        .where(Membership.tenant_id == tenant_id, Role.is_administrator)
    )


async def has_administrator(db: AsyncSession, tenant_id: uuid.UUID) -> bool:
    return (await db.execute(administrators_of(tenant_id).limit(1))).first() is not None


async def company_name(db: AsyncSession, tenant_id: uuid.UUID) -> str:
    return (await db.execute(select(Tenant.name).where(Tenant.id == tenant_id))).scalar_one()


async def administrator_role_id(db: AsyncSession, tenant_id: uuid.UUID) -> uuid.UUID:
    statement = select(Role.id).where(Role.tenant_id == tenant_id, Role.is_administrator)
    return (await db.execute(statement)).scalar_one()


async def delete_invitations_of_role(
    db: AsyncSession, tenant_id: uuid.UUID, role_id: uuid.UUID
) -> Sequence[Row[uuid.UUID, str]]:
    """(ID, email) of each one that was deleted."""
    statement = (
        delete(Invitation)
        .where(Invitation.tenant_id == tenant_id, Invitation.role_id == role_id)
        .returning(Invitation.id, Invitation.email)
    )
    return (await db.execute(statement)).all()


# ---- as mrp_app: inside the current company

_MEMBERS = (
    select(Membership, Role, AppUser.email, AppUser.name)
    .join(Role, (Role.tenant_id == Membership.tenant_id) & (Role.id == Membership.role_id))
    .join(AppUser, AppUser.id == Membership.user_id)
)


async def list_members(db: AsyncSession) -> Sequence[Row[Membership, Role, str, str]]:
    return (await db.execute(_MEMBERS.order_by(AppUser.name, Membership.id))).all()


async def member_by_id(
    db: AsyncSession, member_id: uuid.UUID
) -> Row[Membership, Role, str, str] | None:
    return (await db.execute(_MEMBERS.where(Membership.id == member_id))).one_or_none()


async def is_member(db: AsyncSession, email: str) -> bool:
    statement = _MEMBERS.where(AppUser.email == email)
    return (await db.execute(statement)).first() is not None


async def lock_administrators(db: AsyncSession) -> int:
    """How many active administrators there are. Others who want to change one wait here, so two
    administrators cannot deactivate each other at the same moment (AC-IAM-39)."""
    role_id = (
        await db.execute(select(Role.id).where(Role.is_administrator).with_for_update())
    ).scalar_one()
    count = (
        select(func.count())
        .select_from(Membership)
        .where(Membership.role_id == role_id, Membership.status == "active")
    )
    return (await db.execute(count)).scalar_one()


async def list_roles(db: AsyncSession) -> Sequence[Role]:
    order = (Role.is_administrator.desc(), Role.preset.is_(None), Role.name, Role.preset)
    return (await db.execute(select(Role).order_by(*order))).scalars().all()


async def role_by_id(db: AsyncSession, role_id: uuid.UUID, *, lock: bool = False) -> Role | None:
    statement = select(Role).where(Role.id == role_id)
    if lock:
        statement = statement.with_for_update()
    return (await db.execute(statement)).scalar_one_or_none()


async def list_invitations(
    db: AsyncSession,
) -> Sequence[Row[Invitation, Role, bool]]:
    statement = (
        select(Invitation, Role, (Invitation.expires_at <= func.now()).label("expired"))
        .join(Role, (Role.tenant_id == Invitation.tenant_id) & (Role.id == Invitation.role_id))
        .order_by(Invitation.created_at.desc())
    )
    return (await db.execute(statement)).all()


async def invitation_by_id(
    db: AsyncSession, invitation_id: uuid.UUID
) -> Row[Invitation, Role] | None:
    statement = (
        select(Invitation, Role)
        .join(Role, (Role.tenant_id == Invitation.tenant_id) & (Role.id == Invitation.role_id))
        .where(Invitation.id == invitation_id)
    )
    return (await db.execute(statement)).one_or_none()


async def invitation_end(db: AsyncSession) -> datetime:
    return (await db.execute(select(func.now() + INVITATION_LIFE))).scalar_one()
