"""Members, roles and invitations of a company, and what the platform module needs.

Nobody may hand out, or act on, more rights than they have themselves (FR-IAM-07).
"""

import logging
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.access import Access, not_found
from app.core.action_log import changed, record
from app.core.credentials import new_token
from app.core.errors import AppError
from app.core.once import Submission, earlier_result, remember
from app.core.permissions import PERMISSIONS, with_read
from app.core.versions import check_version
from app.integrations.email import EmailNotSent, Mailer
from app.modules.identity import accounts, messages, repository
from app.modules.identity.models import PRESET_LABEL, Invitation, Role
from app.modules.identity.schemas import Locale, MyCompany, RoleSummary

__all__ = ["Locale", "MyCompany", "RoleSummary"]  # for the answer of GET /me
logger = logging.getLogger("app.identity")

type Database = async_sessionmaker[AsyncSession]

_SEE_MEMBERS = ["members:read", "roles:read"]
_ITEMS = ["items:create", "items:delete", "items:read", "items:update"]
_PRICES = ["prices:read", "prices:update"]
_VENDORS = ["vendors:create", "vendors:delete", "vendors:read", "vendors:update"]
_COSTS = ["costs:read", "costs:update"]
_CUSTOMERS = ["customers:create", "customers:delete", "customers:read", "customers:update"]
_INQUIRIES = ["inquiries:create", "inquiries:delete", "inquiries:read", "inquiries:update"]
_QUOTATIONS = [
    "quotations:create",
    "quotations:delete",
    "quotations:read",
    "quotations:update",
]
_ORDERS = [f"customer_orders:{action}" for action in ("create", "delete", "read", "update")]
_PURCHASES = [f"purchase_orders:{action}" for action in ("create", "delete", "read", "update")]
_PRODUCTION = [
    f"manufacturing_orders:{action}" for action in ("create", "delete", "read", "update")
]
_SHIPMENTS = [f"shipments:{action}" for action in ("create", "delete", "read", "update")]
_FEEDBACK = [f"feedback:{action}" for action in ("create", "delete", "read", "update")]
_STOCK = ["stock:create", "stock:delete", "stock:read", "stock:update"]
_RECIPES = [
    f"{resource}:{action}"
    for resource in ("boms", "routings", "work_centers")
    for action in ("create", "delete", "read", "update")
]
# BR-IAM; every module adds the permissions of its data, and gives them to existing companies in
# its migration.
PRESET_ROLES: dict[str, list[str]] = {
    "administrator": [],  # has every permission, also future ones
    "manager": [
        *_FEEDBACK,
        *_SHIPMENTS,
        *_SEE_MEMBERS,
        *_ITEMS,
        *_PRICES,
        *_CUSTOMERS,
        *_INQUIRIES,
        *_QUOTATIONS,
        *_ORDERS,
        *_RECIPES,
        *_PURCHASES,
        *_PRODUCTION,
        *_VENDORS,
        *_COSTS,
        *_STOCK,
        "settings:read",
    ],
    "sales": [
        *_FEEDBACK,
        *_SHIPMENTS,
        "items:read",
        *_PRICES,
        *_CUSTOMERS,
        *_INQUIRIES,
        *_QUOTATIONS,
        *_ORDERS,
        "boms:read",
        "manufacturing_orders:read",
        "purchase_orders:read",
        "stock:read",
    ],
    "engineering": [
        "feedback:read",
        "feedback:update",
        "shipments:read",
        *_ITEMS,
        *_RECIPES,
        "customer_orders:read",
        "customers:read",
        "inquiries:read",
        "inquiries:update",
        "manufacturing_orders:read",
        "purchase_orders:read",
        "vendors:read",
        *_COSTS,
        "stock:read",
    ],
    "planning": [
        "feedback:read",
        "feedback:update",
        "shipments:read",
        *_ITEMS,
        *_RECIPES,
        "customer_orders:read",
        "customers:read",
        "inquiries:read",
        *_PRODUCTION,
        "purchase_orders:read",
        "vendors:read",
        *_COSTS,
        "stock:read",
        "stock:update",
    ],
    "purchasing": [
        "feedback:read",
        "shipments:read",
        "items:create",
        "items:read",
        "items:update",
        "boms:read",
        "customer_orders:read",
        "manufacturing_orders:read",
        *_PURCHASES,
        *_VENDORS,
        *_COSTS,
        "stock:read",
    ],
    "warehouse": [
        "feedback:create",
        "feedback:read",
        "feedback:update",
        *_SHIPMENTS,
        "items:read",
        "boms:read",
        "customer_orders:read",
        "customers:read",
        "manufacturing_orders:read",
        "purchase_orders:read",
        "vendors:read",
        *_STOCK,
    ],
    "viewer": [
        "feedback:read",
        "shipments:read",
        *_SEE_MEMBERS,
        "items:read",
        "boms:read",
        "routings:read",
        "work_centers:read",
        "customer_orders:read",
        "customers:read",
        "inquiries:read",
        "manufacturing_orders:read",
        "purchase_orders:read",
        "vendors:read",
        "stock:read",
    ],
}

create_reset_token = accounts.create_reset_token
administrators_of = repository.administrators_of
administrator_role = repository.administrator_role
get_me = accounts.get_me
permissions_of = accounts.permissions_of


@dataclass(frozen=True)
class MemberView:
    id: uuid.UUID
    email: str
    name: str
    status: str
    role: Role


@dataclass(frozen=True)
class InvitationView:
    id: uuid.UUID
    email: str
    role: Role
    expires_at: datetime
    expired: bool


def _forbidden(code: str) -> AppError:
    return AppError(403, code, f"error.{code}")


def _conflict(code: str) -> AppError:
    return AppError(409, code, f"error.{code}")


def _is_above(actor: Access, role: Role) -> bool:
    return not accounts.permissions_of(role) <= actor.permissions or (
        role.is_administrator and not actor.is_administrator
    )


def _check_not_above(actor: Access, role: Role) -> None:
    if _is_above(actor, role):
        raise _forbidden("more_rights_than_own")


def _checked_permissions(actor: Access, permissions: Iterable[str]) -> list[str]:
    wanted = set(permissions)
    if not wanted <= PERMISSIONS:
        raise AppError(422, "validation_error", "error.validation", ["permissions"])
    complete = with_read(wanted)
    if not set(complete) <= actor.permissions:
        raise _forbidden("more_rights_than_own")
    return complete


# ---- members


@dataclass(frozen=True)
class MemberName:
    """For other modules, which may show who looks after something to people who may not see the
    list of members."""

    id: uuid.UUID  # of the membership
    name: str
    active: bool


async def member_names(db: AsyncSession) -> list[MemberName]:
    """In the order of the names."""
    members = await repository.list_members(db)
    return [MemberName(m.id, name, m.status == "active") for m, _, _, name in members]


async def member_name(db: AsyncSession, member_id: uuid.UUID) -> MemberName | None:
    row = await repository.member_by_id(db, member_id)
    return MemberName(row[0].id, row[3], row[0].status == "active") if row else None


async def list_members(database: Database) -> list[MemberView]:
    async with database.begin() as db:
        return [
            MemberView(m.id, email, name, m.status, role)
            for m, role, email, name in await repository.list_members(db)
        ]


async def update_member(
    database: Database,
    actor: Access,
    member_id: uuid.UUID,
    role_id: uuid.UUID | None,
    status: str | None,
) -> MemberView:
    async with database.begin() as db:
        administrators = await repository.lock_administrators(db)
        row = await repository.member_by_id(db, member_id)
        if row is None:
            raise not_found()
        member, role, email, name = row
        new_role = role
        if role_id is not None and role_id != role.id:
            found = await repository.role_by_id(db, role_id)
            if found is None:
                raise AppError(422, "validation_error", "error.validation", ["role_id"])
            new_role = found
        new_status = status or member.status

        was_administrator = role.is_administrator and member.status == "active"
        stays_administrator = new_role.is_administrator and new_status == "active"
        if was_administrator and not stays_administrator and administrators == 1:
            raise _conflict("last_administrator")
        if new_role is not role and member.id == actor.membership_id:
            raise _forbidden("own_role")
        _check_not_above(actor, role)
        _check_not_above(actor, new_role)
        before = {"role": role.label, "status": member.status}
        differences = changed(before, {"role": new_role.label, "status": new_status})
        member.role_id = new_role.id
        member.status = new_status
        if differences:
            action = "status" if "status" in differences else "update"
            await record(db, action, "member", member.id, name, differences)
        return MemberView(member.id, email, name, new_status, new_role)


async def remove_member(database: Database, actor: Access, member_id: uuid.UUID) -> None:
    async with database.begin() as db:
        administrators = await repository.lock_administrators(db)
        row = await repository.member_by_id(db, member_id)
        if row is None:
            raise not_found()
        member, role, _, name = row
        if role.is_administrator and member.status == "active" and administrators == 1:
            raise _conflict("last_administrator")
        _check_not_above(actor, role)
        await db.delete(member)
        await record(db, "delete", "member", member.id, name)


# ---- roles


async def list_roles(database: Database) -> Sequence[Role]:
    async with database.begin() as db:
        return await repository.list_roles(db)


async def create_role(
    database: Database, actor: Access, sent: Submission, name: str, permissions: Iterable[str]
) -> Role:
    role = Role(name=_checked_name(name), permissions=_checked_permissions(actor, permissions))
    try:
        async with database.begin() as db:
            if (earlier := await earlier_result(db, sent)) is not None:
                found = await repository.role_by_id(db, earlier)
                if found is None:  # deleted since
                    raise not_found()
                return found
            db.add(role)
            await db.flush()
            await remember(db, sent, role.id)
            content = {key: (None, value) for key, value in _state(role).items()}
            await record(db, "create", "role", role.id, role.label, content)
            return role
    except IntegrityError:
        raise _conflict("name_taken") from None


async def list_assignable_roles(database: Database, actor: Access) -> list[Role]:
    return [role for role in await list_roles(database) if not _is_above(actor, role)]


def _state(role: Role) -> dict[str, Any]:
    return {"name": role.label, "permissions": list(role.permissions)}


def _checked_name(name: str) -> str:
    if name.lower().startswith(PRESET_LABEL):
        raise AppError(422, "validation_error", "error.validation", ["name"])
    return name


async def _editable_role(db: AsyncSession, actor: Access, role_id: uuid.UUID, version: int) -> Role:
    role = await repository.role_by_id(db, role_id, lock=True)
    if role is None:
        raise not_found()
    if role.is_administrator:
        raise _forbidden("administrator_role")
    if role.id == actor.role_id:
        raise _forbidden("own_role")
    _check_not_above(actor, role)
    await check_version(db, "role", role, version)
    return role


async def update_role(
    database: Database,
    actor: Access,
    role_id: uuid.UUID,
    version: int,
    name: str | None,
    permissions: Iterable[str] | None,
) -> Role:
    try:
        async with database.begin() as db:
            role = await _editable_role(db, actor, role_id, version)
            before = _state(role)
            if name is not None:
                role.name = _checked_name(name)
            if permissions is not None:
                role.permissions = _checked_permissions(actor, permissions)
            if differences := changed(before, _state(role)):
                await record(db, "update", "role", role.id, role.label, differences)
            await db.flush()
            return role
    except IntegrityError:
        raise _conflict("name_taken") from None


async def delete_role(database: Database, actor: Access, role_id: uuid.UUID, version: int) -> None:
    try:
        async with database.begin() as db:
            role = await _editable_role(db, actor, role_id, version)
            await db.delete(role)
            await record(db, "delete", "role", role.id, role.label)
    except IntegrityError:  # a member or an open invitation refers to it
        raise _conflict("role_in_use") from None


# ---- invitations


async def list_invitations(database: Database) -> list[InvitationView]:
    async with database.begin() as db:
        return [
            InvitationView(i.id, i.email, role, i.expires_at, expired)
            for i, role, expired in await repository.list_invitations(db)
        ]


async def invite(database: Database, actor: Access, email: str, role_id: uuid.UUID) -> str:
    """The secret of the link; only its hash is stored."""
    token, token_hash = new_token()
    try:
        async with database.begin() as db:
            role = await repository.role_by_id(db, role_id)
            if role is None:
                raise AppError(422, "validation_error", "error.validation", ["role_id"])
            _check_not_above(actor, role)
            if await repository.is_member(db, email):
                raise _conflict("already_member")
            expires_at = await repository.invitation_end(db)
            invitation = Invitation(
                email=email, role_id=role_id, token_hash=token_hash, expires_at=expires_at
            )
            db.add(invitation)
            await db.flush()
            chosen = {"role": (None, role.label)}
            await record(db, "create", "invitation", invitation.id, email, chosen)
        return token
    except IntegrityError:
        raise _conflict("already_invited") from None


async def renew_invitation(
    database: Database, actor: Access, invitation_id: uuid.UUID
) -> tuple[str, str]:
    """(email, new secret); the old link stops working."""
    token, token_hash = new_token()
    async with database.begin() as db:
        invitation = await _own_invitation(db, actor, invitation_id)
        invitation.token_hash = token_hash
        invitation.expires_at = await repository.invitation_end(db)
        renewed = {"link": None}
        await record(db, "update", "invitation", invitation.id, invitation.email, renewed)
        return invitation.email, token


async def withdraw_invitation(database: Database, actor: Access, invitation_id: uuid.UUID) -> None:
    async with database.begin() as db:
        invitation = await _own_invitation(db, actor, invitation_id)
        await db.delete(invitation)
        await record(db, "delete", "invitation", invitation.id, invitation.email)


async def _own_invitation(db: AsyncSession, actor: Access, invitation_id: uuid.UUID) -> Invitation:
    row = await repository.invitation_by_id(db, invitation_id)
    if row is None:
        raise not_found()
    invitation, role = row
    _check_not_above(actor, role)
    return invitation


async def send_invitation(mailer: Mailer | None, email: str, company: str, link: str) -> bool:
    """False: not configured or not sent; the link is shown for copying anyway."""
    if mailer is None:
        return False
    subject, body = messages.invitation(company, link)
    try:
        await mailer.send(email, subject, body)
        return True
    except EmailNotSent as exc:
        logger.warning("invitation mail not sent: %s", exc)
        return False


async def company_name(auth: Database, tenant_id: uuid.UUID) -> str:
    async with auth.begin() as db:
        return await repository.company_name(db, tenant_id)


# ---- for the platform module; `db` is a transaction of mrp_auth


async def set_up_company(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """The preset roles of a new company (FR-IAM-07)."""
    db.add_all(
        Role(
            tenant_id=tenant_id,
            preset=preset,
            is_administrator=preset == "administrator",
            permissions=permissions,
        )
        for preset, permissions in PRESET_ROLES.items()
    )
    await db.flush()


async def invite_first_administrator(db: AsyncSession, tenant_id: uuid.UUID, email: str) -> str:
    """Replaces an earlier invitation of an administrator. Refused as soon as the company has
    one: from then on only the company itself invites people (AC-ADM-07)."""
    if await repository.has_administrator(db, tenant_id):
        raise _conflict("administrator_exists")
    role_id = (await repository.administrator_role(db, tenant_id)).id
    for replaced, old_email in await repository.delete_invitations_of_role(db, tenant_id, role_id):
        await record(db, "delete", "invitation", replaced, old_email, tenant_id=tenant_id)
    token, token_hash = new_token()
    invitation = Invitation(
        tenant_id=tenant_id,
        email=email,
        role_id=role_id,
        token_hash=token_hash,
        expires_at=await repository.invitation_end(db),
    )
    db.add(invitation)
    await db.flush()
    await record(db, "create", "invitation", invitation.id, email, tenant_id=tenant_id)
    return token
