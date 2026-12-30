"""The platform's own staff: their accounts, and the companies they open (FR-ADM).

Uses mrp_auth, which cannot read business data. Nothing here gives access to the data of a
company: that waits for the record of who saw and changed what (FR-ADM-05).
"""

import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import attempts
from app.core.access import Access, OperatorPrincipal, Principal, not_found, not_signed_in
from app.core.action_log import Action, Changes, record
from app.core.actor import Actor
from app.core.credentials import (
    check_new_password,
    hash_password,
    hash_token,
    new_token,
    verify_password,
)
from app.core.errors import AppError
from app.core.permissions import PERMISSIONS
from app.core.tenant_tables import Tenant
from app.modules.identity import service as identity
from app.modules.platform import repository
from app.modules.platform.models import OPERATOR_SESSIONS, SUPPORT_VISITS, Operator, SupportVisit

type Database = async_sessionmaker[AsyncSession]
type SetUp = Callable[[AsyncSession, uuid.UUID], Awaitable[None]]
send_invitation = identity.send_invitation

MIN_PASSWORD_LENGTH = 12


@dataclass(frozen=True)
class CompanyView:
    id: uuid.UUID
    name: str
    status: str
    created_at: datetime
    administrator_joined: bool
    stock_differs: bool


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
        await _end_visits(db, SUPPORT_VISITS.expired)
        return await OPERATOR_SESSIONS.start(db, operator.id)


async def sign_out(auth: Database, token: str | None) -> None:
    if token:
        async with auth.begin() as db:
            operator_id = await OPERATOR_SESSIONS.end(db, token)
            if operator_id is not None:
                await repository.lock_operator(db, operator_id)
                await _end_visits(db, SupportVisit.owner_id == operator_id)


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
        await _end_everything(db, operator.id)
        await attempts.clear(db, attempts.operator_key(username))


async def set_operator_active(auth: Database, username: str, active: bool) -> None:
    async with auth.begin() as db:
        operator = await _operator(db, normal(username))
        operator.disabled_at = None if active else func.now()
        await _end_everything(db, operator.id)


async def _end_everything(db: AsyncSession, operator_id: uuid.UUID) -> None:
    await OPERATOR_SESSIONS.end_all(db, operator_id)
    await _end_visits(db, SupportVisit.owner_id == operator_id)


async def _operator(db: AsyncSession, username: str) -> Operator:
    operator = await repository.operator_by_username(db, username, lock=True)
    if operator is None:
        raise not_found()
    return operator


# ---- companies


async def list_companies(auth: Database) -> Sequence[CompanyView]:
    async with auth.begin() as db:
        await _end_visits(db, SUPPORT_VISITS.expired)
        return [
            CompanyView(t.id, t.name, t.status, t.created_at, joined, differs)
            for t, joined, differs in await repository.list_companies(db)
        ]


async def create_company(
    auth: Database, name: str, email: str, set_up: SetUp
) -> tuple[uuid.UUID, str]:
    """(company, secret of the administrator's link); everything or nothing (AC-ADM-06). `set_up`
    adds what a company starts with; it comes from later modules, which `main.py` knows."""
    async with auth.begin() as db:
        tenant = Tenant(name=name)
        db.add(tenant)
        await db.flush()
        await record(db, "create", "company", tenant.id, name, tenant_id=tenant.id)
        await identity.set_up_company(db, tenant.id)
        await set_up(db, tenant.id)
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


# ---- inside a customer's company (FR-ADM-08)


async def create_visit_ticket(
    auth: Database, operator: OperatorPrincipal, tenant_id: uuid.UUID
) -> str:
    """The secret of a link that opens the office of this company once, also of a suspended one."""
    async with auth.begin() as db:
        await _company(db, tenant_id)
        await repository.lock_operator(db, operator.operator_id)
        if not await repository.still_signed_in(db, operator.session_id):
            raise not_signed_in()  # signed out or disabled at the same moment
        await _end_visits(db, SUPPORT_VISITS.expired)
        ticket, token_hash = new_token()
        db.add(
            SupportVisit(owner_id=operator.operator_id, tenant_id=tenant_id, token_hash=token_hash)
        )
        return ticket


async def start_visit(auth: Database, ticket: str) -> tuple[uuid.UUID, str]:
    """(company, secret of the cookie)"""
    async with auth.begin() as db:
        started = await repository.start_visit(db, ticket)
        if started is None:
            raise AppError(410, "visit_link_invalid", "error.visit_link_invalid")
        visit, token = started
        await _record_visit(db, "visit", visit.owner_id, visit.tenant_id)
        return visit.tenant_id, token


async def find_visitor(auth: Database, token: str) -> Principal | None:
    async with auth.begin() as db:
        # a ticket is no session
        found = await SUPPORT_VISITS.find(db, token, SupportVisit.started_at.is_not(None))
        if found is None:
            return None
        visit = await db.get_one(SupportVisit, found[0])
    return Principal(session_id=visit.id, user_id=visit.owner_id, visited_company=visit.tenant_id)


def access_of_visitor(visitor: Principal, tenant_id: uuid.UUID) -> Access | None:
    """The rights of an administrator, in this one company."""
    if visitor.visited_company != tenant_id:
        return None
    return Access(
        user_id=visitor.user_id,
        name=None,
        tenant_id=tenant_id,
        membership_id=None,
        role_id=None,
        is_administrator=True,
        permissions=PERMISSIONS,
    )


async def end_visit(auth: Database, token: str) -> None:
    async with auth.begin() as db:
        await _end_visits(db, SupportVisit.token_hash == hash_token(token))


async def describe_visit(auth: Database, visitor: Principal) -> tuple[str, Tenant, Any]:
    """(user name of the operator, company, its administrator role)"""
    assert visitor.visited_company is not None
    async with auth.begin() as db:
        operator = await repository.operator_by_id(db, visitor.user_id)
        tenant = await _company(db, visitor.visited_company)
        role = await identity.administrator_role(db, tenant.id)
        return operator.username, tenant, role


async def _end_visits(db: AsyncSession, *which: ColumnElement[bool]) -> None:
    """One that ran out is found the next time an operator signs in, enters a company or opens the
    list of companies; its entry tells when the last action was."""
    for operator_id, tenant_id, started_at, last in await repository.delete_visits(db, *which):
        if started_at is not None:
            when = {"last_action": (None, last.isoformat())}
            await _record_visit(db, "visit_end", operator_id, tenant_id, when)


async def _record_visit(
    db: AsyncSession,
    action: Action,
    operator_id: uuid.UUID,
    tenant_id: uuid.UUID,
    changes: Changes | None = None,
) -> None:
    tenant = await _company(db, tenant_id)
    actor = Actor("operator", operator_id)
    await record(
        db, action, "company", tenant_id, tenant.name, changes, actor=actor, tenant_id=tenant_id
    )
