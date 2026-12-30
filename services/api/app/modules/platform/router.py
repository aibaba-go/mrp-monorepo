"""Endpoints of the platform back office (FR-ADM)."""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from app.core.access import (
    OPERATOR_COOKIE,
    OperatorPrincipal,
    auth_database,
    client_ip,
    delete_cookie,
    operator_only,
    same_site,
    set_cookie,
)
from app.core.fields import Email, InvitationLink, Name, Password
from app.modules.platform import service

router = APIRouter(prefix="/api/v1/admin", tags=["platform"])
AuthDb = Annotated[Any, Depends(auth_database)]


class OperatorSignInRequest(BaseModel):
    username: Annotated[str, Field(max_length=100)]
    password: Password


class OperatorMe(BaseModel):
    username: str


class Company(BaseModel):
    id: uuid.UUID
    name: str
    status: Literal["active", "suspended"]
    created_at: datetime
    administrator_joined: bool
    stock_differs: bool = Field(description="The last nightly check has found differences")


class CreateCompanyRequest(BaseModel):
    name: Name
    administrator_email: Email


class CreatedCompany(BaseModel):
    id: uuid.UUID
    invitation: InvitationLink


class AdministratorRequest(BaseModel):
    email: Email


class ResetLink(BaseModel):
    link: str = Field(description="Shown only now; for this person alone")


class VisitLink(BaseModel):
    link: str = Field(description="Opens the office of the company once, within 60 seconds")


public = APIRouter(prefix="/auth", dependencies=[Depends(same_site)])


@public.post("/sign-in", operation_id="operatorSignIn", status_code=204)
async def sign_in(
    body: OperatorSignInRequest, request: Request, response: Response, auth: AuthDb
) -> None:
    token = await service.sign_in(auth, body.username, body.password, client_ip(request))
    set_cookie(response, request, OPERATOR_COOKIE, token)


@public.post("/sign-out", operation_id="operatorSignOut", status_code=204)
async def sign_out(request: Request, response: Response, auth: AuthDb) -> None:
    await service.sign_out(auth, request.cookies.get(OPERATOR_COOKIE))
    delete_cookie(response, OPERATOR_COOKIE)


@router.get("/me", operation_id="getOperator")
async def me(
    operator: Annotated[OperatorPrincipal, Depends(operator_only)], auth: AuthDb
) -> OperatorMe:
    return OperatorMe(username=await service.username_of(auth, operator.operator_id))


companies = APIRouter(prefix="/companies", dependencies=[Depends(operator_only)])


@companies.get("", operation_id="listCompanies")
async def list_companies(auth: AuthDb) -> list[Company]:
    found = await service.list_companies(auth)
    return [Company.model_validate(view, from_attributes=True) for view in found]


async def _deliver(request: Request, email: str, company: str, token: str) -> InvitationLink:
    link = request.app.state.settings.link("invitation", token)
    sent = await service.send_invitation(request.app.state.mailer, email, company, link)
    return InvitationLink(link=link, email_sent=sent)


@companies.post("", operation_id="createCompany", status_code=201)
async def create_company(
    body: CreateCompanyRequest, request: Request, auth: AuthDb
) -> CreatedCompany:
    set_up = request.app.state.set_up_company
    company_id, token = await service.create_company(
        auth, body.name, body.administrator_email, set_up
    )
    invitation = await _deliver(request, body.administrator_email, body.name, token)
    return CreatedCompany(id=company_id, invitation=invitation)


@companies.post("/{company_id}/invitation", operation_id="inviteAdministratorAgain")
async def invite_administrator_again(
    company_id: uuid.UUID, body: AdministratorRequest, request: Request, auth: AuthDb
) -> InvitationLink:
    name, token = await service.invite_administrator_again(auth, company_id, body.email)
    return await _deliver(request, body.email, name, token)


@companies.post("/{company_id}/visit", operation_id="visitCompany")
async def visit_company(
    company_id: uuid.UUID,
    operator: Annotated[OperatorPrincipal, Depends(operator_only)],
    request: Request,
    auth: AuthDb,
) -> VisitLink:
    ticket = await service.create_visit_ticket(auth, operator, company_id)
    return VisitLink(link=request.app.state.settings.link("visit", ticket))


@companies.post("/{company_id}/suspend", operation_id="suspendCompany", status_code=204)
async def suspend_company(company_id: uuid.UUID, auth: AuthDb) -> None:
    await service.set_company_active(auth, company_id, active=False)


@companies.post("/{company_id}/resume", operation_id="resumeCompany", status_code=204)
async def resume_company(company_id: uuid.UUID, auth: AuthDb) -> None:
    await service.set_company_active(auth, company_id, active=True)


@router.post(
    "/password-reset",
    operation_id="createPasswordResetLink",
    dependencies=[Depends(operator_only)],
)
async def create_password_reset_link(
    body: AdministratorRequest, request: Request, auth: AuthDb
) -> ResetLink:
    token = await service.create_reset_token(auth, body.email)
    return ResetLink(link=request.app.state.settings.link("new-password", token))


router.include_router(public)
router.include_router(companies)
