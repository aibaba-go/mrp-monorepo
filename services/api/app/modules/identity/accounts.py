"""A person's own account: sign in, password, profile, accepting an invitation.

Everything here uses the account mrp_auth. Its callers are the identity router and, through
`service.py`, the platform module.
"""

import logging
import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import attempts
from app.core.access import Access, Principal
from app.core.action_log import Action, Changes, record
from app.core.actor import Actor
from app.core.credentials import check_new_password, hash_password, new_token, verify_password
from app.core.errors import AppError
from app.core.permissions import PERMISSIONS
from app.core.tenant_tables import Tenant
from app.integrations.email import EmailNotSent, Mailer
from app.modules.identity import messages, repository
from app.modules.identity.models import USER_SESSIONS, AppUser, Membership, Role

logger = logging.getLogger("app.identity")

type Database = async_sessionmaker[AsyncSession]


def too_many_attempts() -> AppError:
    return AppError(429, "too_many_attempts", "error.too_many_attempts")


def link_invalid() -> AppError:
    return AppError(410, "link_invalid", "error.link_invalid")


def permissions_of(role: Role) -> frozenset[str]:
    return PERMISSIONS if role.is_administrator else frozenset(role.permissions) & PERMISSIONS


# ---- for every request (core/access.py)


async def find_principal(auth: Database, token: str) -> Principal | None:
    async with auth.begin() as db:
        found = await USER_SESSIONS.find(db, token)
    return Principal(session_id=found[0], user_id=found[1]) if found else None


async def find_access(auth: Database, user_id: uuid.UUID, tenant_id: uuid.UUID) -> Access | None:
    async with auth.begin() as db:
        row = await repository.access_of(db, user_id, tenant_id)
    if row is None:
        return None
    membership_id, role, name = row
    return Access(
        user_id=user_id,
        name=name,
        tenant_id=tenant_id,
        membership_id=membership_id,
        role_id=role.id,
        is_administrator=role.is_administrator,
        permissions=permissions_of(role),
    )


async def record_everywhere(
    db: AsyncSession,
    user: AppUser,
    action: Action,
    changes: Changes | None = None,
    *,
    by_themselves: bool = True,
) -> None:
    """What concerns the account of a person goes into the log of each company they may open."""
    actor = Actor("member", user.id, user.name) if by_themselves else None
    for tenant, _ in await repository.companies_of(db, user.id):
        await record(
            db, action, "account", user.id, user.name, changes, actor=actor, tenant_id=tenant.id
        )


# ---- sign in


async def sign_in(auth: Database, email: str, password: str, ip: str) -> str:
    """The secret for the session cookie. The same answer for an unknown email and a wrong
    password (BR-IAM-002)."""
    account, address = attempts.account_key(email), attempts.address_key(ip)
    async with auth.begin() as db:
        reserved = await attempts.reserve(db, [account, address])
        user = await repository.user_by_email(db, email)
    if reserved is None:
        raise too_many_attempts()
    correct = await verify_password(user.password_hash if user else None, password)
    if user is None or not correct:
        raise AppError(401, "invalid_credentials", "error.invalid_credentials")
    async with auth.begin() as db:
        await attempts.clear(db, account)
        await attempts.take_back(db, address, reserved)
        await record_everywhere(db, user, "sign_in")
        return await USER_SESSIONS.start(db, user.id)


async def sign_out(auth: Database, token: str | None) -> None:
    if token:
        async with auth.begin() as db:
            found = await USER_SESSIONS.find(db, token)
            if found is not None:
                user = await repository.user_by_id(db, found[1])
                await record_everywhere(db, user, "sign_out")
            await USER_SESSIONS.end(db, token)


# ---- profile


async def get_me(auth: Database, user_id: uuid.UUID) -> tuple[AppUser, list[tuple[Tenant, Role]]]:
    async with auth.begin() as db:
        user = await repository.user_by_id(db, user_id)
        return user, [(row[0], row[1]) for row in await repository.companies_of(db, user_id)]


async def update_me(
    auth: Database, user_id: uuid.UUID, name: str | None, locale: str | None
) -> None:
    async with auth.begin() as db:
        user = await repository.user_by_id(db, user_id)
        if name is not None and name != user.name:
            before, user.name = user.name, name
            await record_everywhere(db, user, "update", {"name": (before, name)})
        if locale is not None:
            user.locale = locale


# ---- password


async def _names_of(db: AsyncSession, user: AppUser) -> list[str]:
    """What a password of this person must not be equal to (BR-IAM-001)."""
    return [user.email, *(row[0].name for row in await repository.companies_of(db, user.id))]


async def change_password(auth: Database, principal: Principal, current: str, new: str) -> None:
    async with auth.begin() as db:
        user = await repository.user_by_id(db, principal.user_id)
        names = await _names_of(db, user)
    check_new_password(new, not_equal=names, field="new_password")
    account = attempts.account_key(user.email)
    async with auth.begin() as db:
        reserved = await attempts.reserve(db, [account])
    if reserved is None:
        raise too_many_attempts()
    if not await verify_password(user.password_hash, current):
        raise AppError(422, "wrong_password", "error.wrong_password", ["current_password"])
    password_hash = await hash_password(new)
    async with auth.begin() as db:
        await _set_password(db, user.id, password_hash, keep=principal.session_id)
        await attempts.clear(db, account)


async def _set_password(
    db: AsyncSession, user_id: uuid.UUID, password_hash: str, *, keep: uuid.UUID | None = None
) -> None:
    user = await repository.user_by_id(db, user_id)
    user.password_hash = password_hash
    await repository.delete_password_resets(db, user_id)
    await USER_SESSIONS.end_all(db, user_id, keep=keep)
    await record_everywhere(db, user, "password", {"password": None})


async def send_reset_link(
    auth: Database, mailer: Mailer, email: str, url_of: messages.UrlOf
) -> None:
    """Runs after the response, so neither the answer nor its time shows whether the email has
    an account. Failures are only logged."""
    async with auth.begin() as db:
        if await attempts.reserve(db, [attempts.reset_mail_key(email)]) is None:
            logger.warning("password reset mail held back: too many requests")
            return
    try:
        token = await create_reset_token(auth, email)
        if token is not None:
            subject, body = messages.password_reset(url_of(token))
            await mailer.send(email, subject, body)
    except EmailNotSent as exc:
        logger.error("password reset mail not sent: %s", exc)


async def create_reset_token(
    auth: Database, email: str, *, by_operator: bool = False
) -> str | None:
    """None when nobody has this email."""
    token, token_hash = new_token()
    async with auth.begin() as db:
        user = await repository.user_by_email(db, email)
        if user is None:
            return None
        await repository.add_password_reset(db, user.id, token_hash)
        if by_operator:
            await record_everywhere(db, user, "password_link", by_themselves=False)
    return token


async def reset_password(auth: Database, token: str, password: str) -> None:
    async with auth.begin() as db:
        user = await repository.user_of_reset(db, token)
        if user is None:
            raise link_invalid()
        names = await _names_of(db, user)
    check_new_password(password, not_equal=names)
    password_hash = await hash_password(password)
    async with auth.begin() as db:
        # used up only now, so a refused password does not cost the link
        if await repository.take_password_reset(db, token) is None:
            raise link_invalid()
        await _set_password(db, user.id, password_hash)
        await attempts.clear(db, attempts.account_key(user.email))


# ---- invitation


async def open_invitation(auth: Database, token: str) -> tuple[str, str, bool]:
    """(company name, email, whether this email has an account)"""
    async with auth.begin() as db:
        row = await repository.invitation_by_token(db, token)
        if row is None:
            raise link_invalid()
        invitation, company = row
        user = await repository.user_by_email(db, invitation.email)
    return company, invitation.email, user is not None


async def accept_invitation(
    auth: Database,
    token: str,
    principal: Principal | None,
    name: str | None,
    password: str | None,
) -> tuple[uuid.UUID, str | None]:
    """(company, session secret of a new account). Somebody with an account must have signed in
    with it: the link alone gives no access to an account that exists (AC-IAM-30)."""
    company, email, has_account = await open_invitation(auth, token)
    password_hash = None
    if not has_account:
        if name is None or password is None:
            missing = [f for f, v in (("name", name), ("password", password)) if v is None]
            raise AppError(422, "validation_error", "error.validation", missing)
        check_new_password(password, not_equal=[email, company])
        password_hash = await hash_password(password)
    try:
        async with auth.begin() as db:
            row = await repository.invitation_by_token(db, token, lock=True)
            if row is None:
                raise link_invalid()
            invitation = row[0]
            session = None
            if password_hash is None:
                user = await repository.user_by_email(db, email)
                if principal is None:
                    raise AppError(401, "sign_in_first", "error.sign_in_first")
                if user is None or user.id != principal.user_id:
                    raise AppError(403, "other_account", "error.other_account")
            else:
                user = AppUser(email=email, name=name, password_hash=password_hash)
                db.add(user)
                await db.flush()
                session = await USER_SESSIONS.start(db, user.id)
            tenant_id = invitation.tenant_id
            member = Membership(tenant_id=tenant_id, user_id=user.id, role_id=invitation.role_id)
            db.add(member)
            await db.flush()
            await record(
                db,
                "create",
                "member",
                member.id,
                user.name,
                actor=Actor("member", user.id, user.name),
                tenant_id=tenant_id,
            )
            await db.delete(invitation)
            return tenant_id, session
    except IntegrityError:
        # Another invitation for this email was accepted at the same moment.
        raise AppError(409, "conflict", "error.conflict") from None


def reset_unavailable() -> AppError:
    return AppError(503, "email_unavailable", "error.email_unavailable")
