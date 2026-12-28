"""What the office asks about whoever sits there: a customer, or an operator who visits a company.

Here and not in the identity module, because only this module knows both.
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from app.core.access import (
    USER_COOKIE,
    Principal,
    auth_database,
    delete_cookie,
    same_site,
    set_cookie,
    someone,
)
from app.modules.identity import service as identity
from app.modules.identity.service import Locale, MyCompany, RoleSummary
from app.modules.platform import service

router = APIRouter(prefix="/api/v1")
AuthDb = Annotated[Any, Depends(auth_database)]


class StartVisitRequest(BaseModel):
    token: Annotated[str, Field(max_length=200)]


class StartedVisit(BaseModel):
    company_id: uuid.UUID


class Me(BaseModel):
    id: uuid.UUID
    email: str
    name: str
    locale: Locale
    companies: list[MyCompany]
    visiting: bool = Field(description="A platform operator inside this one company")


@router.post(
    "/auth/visit", operation_id="startVisit", tags=["auth"], dependencies=[Depends(same_site)]
)
async def start_visit(
    body: StartVisitRequest, request: Request, response: Response, auth: AuthDb
) -> StartedVisit:
    company_id, token = await service.start_visit(auth, body.token)
    set_cookie(response, request, USER_COOKIE, token)
    return StartedVisit(company_id=company_id)


@router.post(
    "/auth/sign-out",
    operation_id="signOut",
    status_code=204,
    tags=["auth"],
    dependencies=[Depends(same_site)],
)
async def sign_out(request: Request, response: Response, auth: AuthDb) -> None:
    token = request.cookies.get(USER_COOKIE)
    if token:
        await service.end_visit(auth, token)
        await identity.sign_out(auth, token)
    delete_cookie(response, USER_COOKIE)


@router.get("/me", operation_id="getMe", tags=["me"])
async def get_me(principal: Annotated[Principal, Depends(someone)], auth: AuthDb) -> Me:
    def company(tenant: Any, role: Any) -> MyCompany:
        return MyCompany(
            id=tenant.id,
            name=tenant.name,
            role=RoleSummary.model_validate(role),
            permissions=sorted(identity.permissions_of(role)),
        )

    if principal.visited_company is not None:
        username, tenant, role = await service.describe_visit(auth, principal)
        return Me(
            id=principal.user_id,
            email="",
            name=username,
            locale="en",
            companies=[company(tenant, role)],
            visiting=True,
        )
    user, companies = await identity.get_me(auth, principal.user_id)
    return Me(
        id=user.id,
        email=user.email,
        name=user.name,
        locale=user.locale,  # pyright: ignore[reportArgumentType]  # a check in the database
        companies=[company(tenant, role) for tenant, role in companies],
        visiting=False,
    )
