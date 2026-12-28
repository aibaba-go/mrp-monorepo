"""Who sends a request, in which company, and whether they may (FR-IAM-05, FR-IAM-09).

Every endpoint uses exactly one of these dependencies, or is listed as public:

    requires("members", "update")   a member of the company in X-Tenant-Id, with this permission
    requires_any("a:read", "b:read")   the same, with at least one of these permissions
    signed_in                       a customer account, without a company
    someone                         the same, or an operator who visits a company
    operator_only                   a platform operator

tests/integration/test_access.py fails for an endpoint without one. The answers come from the
modules identity and platform, which `main.py` connects through `Authenticator`; so any module
can use this file without importing them.
"""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Header, Request, Response

from app.core.actor import Actor, actor_var
from app.core.errors import AppError
from app.core.tenancy import enter_company

USER_COOKIE = "mrp_session"
OPERATOR_COOKIE = "mrp_operator"
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@dataclass(frozen=True)
class Principal:
    user_id: uuid.UUID
    session_id: uuid.UUID
    # Set for a platform operator who visits this company (FR-ADM-08); `user_id` is then theirs.
    visited_company: uuid.UUID | None = None


@dataclass(frozen=True)
class Access:
    """Somebody at work in one company: a member, or an operator without membership and role."""

    user_id: uuid.UUID
    name: str | None
    tenant_id: uuid.UUID
    membership_id: uuid.UUID | None
    role_id: uuid.UUID | None
    is_administrator: bool
    permissions: frozenset[str]


@dataclass(frozen=True)
class OperatorPrincipal:
    operator_id: uuid.UUID
    session_id: uuid.UUID


@dataclass(frozen=True)
class Authenticator:
    user: Callable[[str], Awaitable[Principal | None]]
    access: Callable[[Principal, uuid.UUID], Awaitable[Access | None]]
    operator: Callable[[str], Awaitable[OperatorPrincipal | None]]
    # Ends whatever session of the office the secret belongs to.
    end: Callable[[str], Awaitable[None]]


def not_signed_in() -> AppError:
    return AppError(401, "not_signed_in", "error.not_signed_in")


def not_found() -> AppError:
    return AppError(404, "not_found", "error.not_found")


async def same_site(request: Request) -> None:
    """Another website can make a browser send our cookie, but not this header (AC-IAM-20)."""
    if request.method not in _SAFE_METHODS and "x-requested-with" not in request.headers:
        raise AppError(403, "cross_site", "error.cross_site")


async def someone(request: Request, _: Annotated[None, Depends(same_site)]) -> Principal:
    token = request.cookies.get(USER_COOKIE)
    authenticator: Authenticator = request.app.state.authenticator
    principal = await authenticator.user(token) if token else None
    if principal is None:
        raise not_signed_in()
    return principal


async def signed_in(principal: Annotated[Principal, Depends(someone)]) -> Principal:
    """For what concerns an own account: a visiting operator has none here (AC-ADM-23)."""
    if principal.visited_company is not None:
        raise AppError(403, "forbidden", "error.forbidden")
    return principal


async def operator_only(
    request: Request, _: Annotated[None, Depends(same_site)]
) -> OperatorPrincipal:
    token = request.cookies.get(OPERATOR_COOKIE)
    authenticator: Authenticator = request.app.state.authenticator
    principal = await authenticator.operator(token) if token else None
    if principal is None:
        raise not_signed_in()
    actor_var.set(Actor("operator", principal.operator_id))
    return principal


def requires(resource: str, action: str) -> Callable[..., Awaitable[Access]]:
    return requires_any(f"{resource}:{action}")


def requires_any(*permissions: str) -> Callable[..., Awaitable[Access]]:
    async def dependency(
        request: Request,
        principal: Annotated[Principal, Depends(someone)],
        x_tenant_id: Annotated[str | None, Header()] = None,
    ) -> Access:
        if x_tenant_id is None:
            raise AppError(400, "company_required", "error.company_required")
        try:
            tenant_id = uuid.UUID(x_tenant_id)
        except ValueError:
            raise not_found() from None
        authenticator: Authenticator = request.app.state.authenticator
        access = await authenticator.access(principal, tenant_id)
        if access is None:  # unknown, suspended or not a member: the same answer
            raise not_found()
        enter_company(tenant_id)
        kind = "operator" if principal.visited_company else "member"
        actor_var.set(Actor(kind, access.user_id, access.name))
        if access.permissions.isdisjoint(permissions):
            raise AppError(403, "forbidden", "error.forbidden")
        return access

    dependency.permissions = frozenset(permissions)  # type: ignore[attr-defined]  # read by the test
    return dependency


def set_cookie(response: Response, request: Request, name: str, token: str) -> None:
    """Without an end date: the server decides when the session is over."""
    secure: bool = request.app.state.settings.secure_cookies
    response.set_cookie(name, token, httponly=True, secure=secure, samesite="lax", path="/api")


async def open_office(response: Response, request: Request, token: str) -> None:
    """Whoever was signed in in this browser before is not any more, also not on the server."""
    await close_office(request)
    set_cookie(response, request, USER_COOKIE, token)


async def close_office(request: Request) -> None:
    before = request.cookies.get(USER_COOKIE)
    if before:
        authenticator: Authenticator = request.app.state.authenticator
        await authenticator.end(before)


def delete_cookie(response: Response, name: str) -> None:
    response.delete_cookie(name, path="/api")


def client_ip(request: Request) -> str:
    """Set by uvicorn from the address that Caddy reports."""
    return request.client.host if request.client else "unknown"


def auth_database(request: Request) -> Any:
    return request.app.state.auth_sessionmaker


def database(request: Request) -> Any:
    return request.app.state.sessionmaker
