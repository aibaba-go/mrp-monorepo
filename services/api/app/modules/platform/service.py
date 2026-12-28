"""The platform's own staff: their accounts, and the companies they open (FR-ADM).

Uses mrp_auth, which cannot read business data. Nothing here gives access to the data of a
company: that waits for the record of who saw and changed what (FR-ADM-05).
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import attempts
from app.core.access import OperatorPrincipal, not_found
from app.core.action_log import record
from app.core.credentials import check_new_password, hash_password, verify_password
from app.core.errors import AppError
from app.core.tenant_tables import Tenant
from app.modules.identity import service as identity
from app.modules.platform import repository
from app.modules.platform.models import OPERATOR_SESSIONS, Operator

type Database = async_sessionmaker[AsyncSession]
send_invitation = identity.send_invitation

MIN_PASSWORD_LENGTH = 12


@dataclass(frozen=True)
class CompanyView:
    id: uuid.UUID
    name: str
    status: str
    created_at: datetime
    administrator_joined: bool


# ---- sign in


async def find_operator(auth: Database, token: str) -> OperatorPrincipal | None:
    async with auth.begin() as db:
        found = await OPERATOR_SESSIONS.find(db, token)
    return OperatorPrincipal(session_id=found[0], operator_id=found[1]) if found else None


async def sign_in(auth: Database, username: str, password: str, ip: str) -> str:
    username = normal(username)
    account, address = attempts.operator_key(username), attempts.address_key(ip)
    async with auth.begin() as db:
        reserved = await attempts.reserve(db, [account, address])
        operator = await repository.operator_by_username(db, username)
    if reserved is None:
        raise AppError(429, "too_many_attempts", "error.too_many_attempts")
    active = operator is not None and operator.disabled_at is None
    correct = await verify_password(operator.password_hash if operator else None, password)
    if operator is None or not active or not correct:
        raise AppError(401, "invalid_credentials", "error.invalid_credentials")
    async with auth.begin() as db:
        await attempts.clear(db, account)
        await attempts.take_back(db, address, reserved)
        return await OPERATOR_SESSIONS.start(db, operator.id)


async def sign_out(auth: Database, token: str | None) -> None:
    if token:
        async with auth.begin() as db:
            await OPERATOR_SESSIONS.end(db, token)


async def username_of(auth: Database, operator_id: uuid.UUID) -> str:
    async with auth.begin() as db:
        return (await repository.operator_by_id(db, operator_id)).username


# ---- accounts, only from the command line


def normal(username: str) -> str:
    return username.strip().lower()


def _check_password(username: str, password: str) -> None:
    check_new_password(password, not_equal=[username], minimum=MIN_PASSWORD_LENGTH)


async def create_operator(auth: Database, username: str, password: str) -> None:
    username = normal(username)
    if not username:
        raise AppError(422, "validation_error", "error.validation", ["username"])
    _check_password(username, password)
    password_hash = await hash_password(password)
    try:
        async with auth.begin() as db:
            db.add(Operator(username=username, password_hash=password_hash))
    except IntegrityError:
        raise AppError(409, "name_taken", "error.name_taken") from None


async def set_operator_password(auth: Database, username: str, password: str) -> None:
    username = normal(username)
    _check_password(username, password)
    password_hash = await hash_password(password)
    async with auth.begin() as db:
        operator = await _operator(db, username)
        operator.password_hash = password_hash
        await OPERATOR_SESSIONS.end_all(db, operator.id)
        await attempts.clear(db, attempts.operator_key(username))


async def set_operator_active(auth: Database, username: str, active: bool) -> None:
    async with auth.begin() as db:
        operator = await _operator(db, normal(username))
        operator.disabled_at = None if active else func.now()
        await OPERATOR_SESSIONS.end_all(db, operator.id)


async def _operator(db: AsyncSession, username: str) -> Operator:
    operator = await repository.operator_by_username(db, username)
    if operator is None:
        raise not_found()
    return operator


# ---- companies


async def list_companies(auth: Database) -> Sequence[CompanyView]:
    async with auth.begin() as db:
        return [
            CompanyView(t.id, t.name, t.status, t.created_at, joined)
            for t, joined in await repository.list_companies(db)
        ]


async def create_company(auth: Database, name: str, email: str) -> tuple[uuid.UUID, str]:
    """(company, secret of the administrator's link); everything or nothing (AC-ADM-06)."""
    async with auth.begin() as db:
        tenant = Tenant(name=name)
        db.add(tenant)
        await db.flush()
        await record(db, "create", "company", tenant.id, name, tenant_id=tenant.id)
        await identity.set_up_company(db, tenant.id)
        return tenant.id, await identity.invite_first_administrator(db, tenant.id, email)


async def invite_administrator_again(
    auth: Database, tenant_id: uuid.UUID, email: str
) -> tuple[str, str]:
    """(company name, secret of the new link)"""
    async with auth.begin() as db:
        tenant = await _company(db, tenant_id)
        return tenant.name, await identity.invite_first_administrator(db, tenant_id, email)


async def set_company_active(auth: Database, tenant_id: uuid.UUID, active: bool) -> None:
    async with auth.begin() as db:
        tenant = await _company(db, tenant_id)
        before, tenant.status = tenant.status, "active" if active else "suspended"
        if before != tenant.status:
            change = {"status": (before, tenant.status)}
            await record(
                db, "status", "company", tenant.id, tenant.name, change, tenant_id=tenant.id
            )


async def _company(db: AsyncSession, tenant_id: uuid.UUID) -> Tenant:
    tenant = await repository.company_by_id(db, tenant_id)
    if tenant is None:
        raise not_found()
    return tenant


async def create_reset_token(auth: Database, email: str) -> str:
    token = await identity.create_reset_token(auth, email, by_operator=True)
    if token is None:
        raise not_found()
    return token
