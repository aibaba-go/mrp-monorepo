"""Endpoints for people, members, roles and invitations (FR-IAM)."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response

from app.core.access import (
    USER_COOKIE,
    Access,
    Principal,
    auth_database,
    client_ip,
    database,
    delete_cookie,
    requires,
    requires_any,
    same_site,
    set_cookie,
    signed_in,
)
from app.core.fields import InvitationLink
from app.core.once import Submission, submission
from app.core.versions import based_on
from app.modules.identity import accounts, schemas, service

router = APIRouter(prefix="/api/v1")
AuthDb = Annotated[Any, Depends(auth_database)]
Db = Annotated[Any, Depends(database)]
SignedIn = Annotated[Principal, Depends(signed_in)]
BasedOn = Annotated[int, Depends(based_on)]

# ---- public: whoever sends these is not signed in

public = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(same_site)])


@public.post("/sign-in", operation_id="signIn", status_code=204)
async def sign_in(
    body: schemas.SignInRequest, request: Request, response: Response, auth: AuthDb
) -> None:
    token = await accounts.sign_in(auth, body.email, body.password, client_ip(request))
    set_cookie(response, request, USER_COOKIE, token)


@public.post("/sign-out", operation_id="signOut", status_code=204)
async def sign_out(request: Request, response: Response, auth: AuthDb) -> None:
    await accounts.sign_out(auth, request.cookies.get(USER_COOKIE))
    delete_cookie(response, USER_COOKIE)


@public.post("/password-reset/request", operation_id="requestPasswordReset", status_code=204)
async def request_password_reset(
    body: schemas.ResetRequest, request: Request, tasks: BackgroundTasks, auth: AuthDb
) -> None:
    mailer, settings = request.app.state.mailer, request.app.state.settings
    if mailer is None:
        raise accounts.reset_unavailable()

    def url_of(token: str) -> str:
        return settings.link("new-password", token)

    tasks.add_task(accounts.send_reset_link, auth, mailer, body.email, url_of)


@public.post("/password-reset/confirm", operation_id="confirmPasswordReset", status_code=204)
async def confirm_password_reset(body: schemas.ConfirmResetRequest, auth: AuthDb) -> None:
    await accounts.reset_password(auth, body.token, body.password)


@public.post("/invitation/open", operation_id="openInvitation")
async def open_invitation(
    body: schemas.OpenInvitationRequest, auth: AuthDb
) -> schemas.OpenInvitation:
    company, email, has_account = await accounts.open_invitation(auth, body.token)
    return schemas.OpenInvitation(company_name=company, email=email, has_account=has_account)


@public.post("/invitation/accept", operation_id="acceptInvitation")
async def accept_invitation(
    body: schemas.AcceptInvitationRequest, request: Request, response: Response, auth: AuthDb
) -> schemas.AcceptedInvitation:
    token = request.cookies.get(USER_COOKIE)
    principal = await accounts.find_principal(auth, token) if token else None
    company_id, session = await accounts.accept_invitation(
        auth, body.token, principal, body.name, body.password
    )
    if session is not None:
        set_cookie(response, request, USER_COOKIE, session)
    return schemas.AcceptedInvitation(company_id=company_id)


# ---- the person who is signed in

me = APIRouter(prefix="/me", tags=["me"])


@me.get("", operation_id="getMe")
async def get_me(principal: SignedIn, auth: AuthDb) -> schemas.Me:
    user, companies = await accounts.get_me(auth, principal.user_id)
    return schemas.Me(
        id=user.id,
        email=user.email,
        name=user.name,
        locale=user.locale,  # pyright: ignore[reportArgumentType]  # a check in the database
        companies=[
            schemas.MyCompany(
                id=tenant.id,
                name=tenant.name,
                role=schemas.RoleSummary.model_validate(role),
                permissions=sorted(accounts.permissions_of(role)),
            )
            for tenant, role in companies
        ],
    )


@me.patch("", operation_id="updateMe", status_code=204)
async def update_me(body: schemas.UpdateMeRequest, principal: SignedIn, auth: AuthDb) -> None:
    await accounts.update_me(auth, principal.user_id, body.name, body.locale)


@me.put("/password", operation_id="changePassword", status_code=204)
async def change_password(
    body: schemas.ChangePasswordRequest, principal: SignedIn, auth: AuthDb
) -> None:
    await accounts.change_password(auth, principal, body.current_password, body.new_password)


# ---- inside a company

members = APIRouter(prefix="/members", tags=["members"])


def _member(view: service.MemberView) -> schemas.Member:
    return schemas.Member.model_validate(view, from_attributes=True)


@members.get("", operation_id="listMembers", dependencies=[Depends(requires("members", "read"))])
async def list_members(db: Db) -> list[schemas.Member]:
    return [_member(view) for view in await service.list_members(db)]


@members.patch("/{member_id}", operation_id="updateMember")
async def update_member(
    member_id: uuid.UUID,
    body: schemas.UpdateMemberRequest,
    actor: Annotated[Access, Depends(requires("members", "update"))],
    db: Db,
) -> schemas.Member:
    return _member(await service.update_member(db, actor, member_id, body.role_id, body.status))


@members.delete("/{member_id}", operation_id="removeMember", status_code=204)
async def remove_member(
    member_id: uuid.UUID,
    actor: Annotated[Access, Depends(requires("members", "delete"))],
    db: Db,
) -> None:
    await service.remove_member(db, actor, member_id)


roles = APIRouter(prefix="/roles", tags=["roles"])


@roles.get("", operation_id="listRoles", dependencies=[Depends(requires("roles", "read"))])
async def list_roles(db: Db) -> list[schemas.RoleDetails]:
    found = await service.list_roles(db)
    return [
        schemas.RoleDetails(
            id=role.id,
            name=role.name,
            preset=role.preset,
            is_administrator=role.is_administrator,
            permissions=sorted(accounts.permissions_of(role)),
            version=role.version,
        )
        for role in found
    ]


@roles.get("/assignable", operation_id="listAssignableRoles")
async def list_assignable_roles(
    actor: Annotated[
        Access, Depends(requires_any("members:create", "members:update", "members:delete"))
    ],
    db: Db,
) -> list[schemas.RoleSummary]:
    """The roles this member may give to others, and whose members they may act on (FR-IAM-20)."""
    found = await service.list_assignable_roles(db, actor)
    return [schemas.RoleSummary.model_validate(role) for role in found]


@roles.post("", operation_id="createRole", status_code=201)
async def create_role(
    body: schemas.RoleRequest,
    actor: Annotated[Access, Depends(requires("roles", "create"))],
    sent: Annotated[Submission, Depends(submission)],
    db: Db,
) -> schemas.RoleDetails:
    role = await service.create_role(db, actor, sent, body.name, body.permissions)
    return schemas.RoleDetails.model_validate(role)


@roles.patch("/{role_id}", operation_id="updateRole")
async def update_role(
    role_id: uuid.UUID,
    body: schemas.UpdateRoleRequest,
    actor: Annotated[Access, Depends(requires("roles", "update"))],
    version: BasedOn,
    db: Db,
) -> schemas.RoleDetails:
    role = await service.update_role(db, actor, role_id, version, body.name, body.permissions)
    return schemas.RoleDetails.model_validate(role)


@roles.delete("/{role_id}", operation_id="deleteRole", status_code=204)
async def delete_role(
    role_id: uuid.UUID,
    actor: Annotated[Access, Depends(requires("roles", "delete"))],
    version: BasedOn,
    db: Db,
) -> None:
    await service.delete_role(db, actor, role_id, version)


invitations = APIRouter(prefix="/invitations", tags=["invitations"])
Inviter = Annotated[Access, Depends(requires("members", "create"))]


async def _deliver(
    request: Request, auth: Any, actor: Access, email: str, token: str
) -> InvitationLink:
    link = request.app.state.settings.link("invitation", token)
    company = await service.company_name(auth, actor.tenant_id)
    sent = await service.send_invitation(request.app.state.mailer, email, company, link)
    return InvitationLink(link=link, email_sent=sent)


@invitations.get(
    "", operation_id="listInvitations", dependencies=[Depends(requires("members", "read"))]
)
async def list_invitations(db: Db) -> list[schemas.InvitationSummary]:
    return [
        schemas.InvitationSummary.model_validate(view, from_attributes=True)
        for view in await service.list_invitations(db)
    ]


@invitations.post("", operation_id="invite", status_code=201)
async def invite(
    body: schemas.InviteRequest, request: Request, actor: Inviter, db: Db, auth: AuthDb
) -> InvitationLink:
    token = await service.invite(db, actor, body.email, body.role_id)
    return await _deliver(request, auth, actor, body.email, token)


@invitations.post("/{invitation_id}/renew", operation_id="renewInvitation")
async def renew_invitation(
    invitation_id: uuid.UUID, request: Request, actor: Inviter, db: Db, auth: AuthDb
) -> InvitationLink:
    email, token = await service.renew_invitation(db, actor, invitation_id)
    return await _deliver(request, auth, actor, email, token)


@invitations.delete("/{invitation_id}", operation_id="withdrawInvitation", status_code=204)
async def withdraw_invitation(invitation_id: uuid.UUID, actor: Inviter, db: Db) -> None:
    await service.withdraw_invitation(db, actor, invitation_id)


for part in (public, me, members, roles, invitations):
    router.include_router(part)
