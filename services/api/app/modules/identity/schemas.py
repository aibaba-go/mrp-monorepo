"""Requests and responses of the identity endpoints."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.fields import Email, Name, Password

Token = Annotated[str, Field(max_length=200)]
Locale = Literal["th", "en", "zh"]
MemberStatus = Literal["active", "inactive"]


class Response(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class SignInRequest(BaseModel):
    email: Email
    password: Password


class RoleSummary(Response):
    id: uuid.UUID
    name: str | None = Field(description="Empty for a preset role that was not renamed")
    preset: str | None
    is_administrator: bool


class MyCompany(BaseModel):
    id: uuid.UUID
    name: str
    role: RoleSummary
    permissions: list[str]


class Me(BaseModel):
    id: uuid.UUID
    email: str
    name: str
    locale: Locale
    companies: list[MyCompany]


class UpdateMeRequest(BaseModel):
    name: Name | None = None
    locale: Locale | None = None


class ChangePasswordRequest(BaseModel):
    current_password: Password
    new_password: Password


class ResetRequest(BaseModel):
    email: Email


class ConfirmResetRequest(BaseModel):
    token: Token
    password: Password


class OpenInvitationRequest(BaseModel):
    token: Token


class OpenInvitation(BaseModel):
    company_name: str
    email: str
    has_account: bool = Field(description="True: sign in with this email first, then accept")


class AcceptInvitationRequest(BaseModel):
    token: Token
    name: Name | None = None
    password: Password | None = None


class AcceptedInvitation(BaseModel):
    company_id: uuid.UUID


class Member(BaseModel):
    id: uuid.UUID
    email: str
    name: str
    status: MemberStatus
    role: RoleSummary


class UpdateMemberRequest(BaseModel):
    role_id: uuid.UUID | None = None
    status: MemberStatus | None = None


class RoleDetails(RoleSummary):
    permissions: list[str]
    version: int = Field(description="Send it back as If-Match with a change")


class RoleRequest(BaseModel):
    name: Name
    permissions: Annotated[list[str], Field(max_length=500)]


class UpdateRoleRequest(BaseModel):
    name: Name | None = None
    permissions: Annotated[list[str], Field(max_length=500)] | None = None


class InviteRequest(BaseModel):
    email: Email
    role_id: uuid.UUID


class InvitationSummary(BaseModel):
    id: uuid.UUID
    email: str
    role: RoleSummary
    expires_at: datetime
    expired: bool
