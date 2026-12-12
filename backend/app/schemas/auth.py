"""Pydantic schemas for authentication, users, and organizations."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


RoleType = Literal["owner", "admin", "manager", "analyst", "viewer"]


class RegisterRequest(BaseModel):
    email: str = Field(min_length=4, max_length=255)
    full_name: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    organization_name: str = Field(min_length=2, max_length=255)
    industry: str | None = "Marketing & E-commerce"
    seed_demo_campaigns: bool = True


class LoginRequest(BaseModel):
    email: str
    password: str
    organization_id: str | None = None


class RefreshRequest(BaseModel):
    refresh_token: str | None = None
    organization_id: str | None = None


class VerifyEmailRequest(BaseModel):
    token: str


class ForgotPasswordRequest(BaseModel):
    email: str


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)


class UpdateProfileRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=255)
    avatar_url: str | None = None


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class OrganizationCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    industry: str | None = None
    website: str | None = None
    products_services: str | None = None
    brand_guidelines: str | None = None
    default_timezone: str = "UTC"


class OrganizationUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    industry: str | None = None
    website: str | None = None
    products_services: str | None = None
    brand_guidelines: str | None = None
    default_timezone: str | None = None
    logo_url: str | None = None


class InviteMemberRequest(BaseModel):
    email: str
    role: RoleType = "analyst"


class AcceptInviteRequest(BaseModel):
    token: str


class UpdateMemberRoleRequest(BaseModel):
    role: RoleType

