"""Organization management, team invitations, RBAC role updates, and audit logs."""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..core.config import settings
from ..core.permissions import AuthContext, get_auth_context, require_permission
from ..core.security import generate_opaque_token, hash_token
from ..db.session import get_db
from ..models.entities import AuditLog, Membership, Organization, User
from ..schemas.auth import (
    AcceptInviteRequest,
    InviteMemberRequest,
    OrganizationCreateRequest,
    OrganizationUpdateRequest,
    UpdateMemberRoleRequest,
)
from ..services.audit_service import record_audit_log
from ..services.billing_service import ensure_org_subscription


router = APIRouter(prefix="/organizations", tags=["Organizations & Team"])


@router.post("", status_code=status.HTTP_201_CREATED)
def create_organization(
    payload: OrganizationCreateRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    slug_base = re.sub(r"[^a-z0-9]+", "-", payload.name.lower()).strip("-") or "org"
    org = Organization(
        name=payload.name.strip(),
        slug=f"{slug_base}-{generate_opaque_token(3).lower()}",
        industry=payload.industry,
        website=payload.website,
        products_services=payload.products_services,
        brand_guidelines=payload.brand_guidelines,
        default_timezone=payload.default_timezone,
    )
    db.add(org)
    db.flush()

    membership = Membership(
        user_id=ctx.user.id,
        organization_id=org.id,
        role="owner",
        status="active",
    )
    db.add(membership)
    ensure_org_subscription(db, org.id)
    record_audit_log(
        db,
        organization_id=org.id,
        user_id=ctx.user.id,
        action="organization.created",
        resource_type="organization",
        resource_id=org.id,
    )
    db.commit()
    return {
        "id": org.id,
        "name": org.name,
        "slug": org.slug,
        "role": "owner",
    }


@router.get("/current")
def get_current_organization(ctx: AuthContext = Depends(require_permission("org:read"))) -> dict[str, Any]:
    o = ctx.organization
    return {
        "id": o.id,
        "name": o.name,
        "slug": o.slug,
        "industry": o.industry,
        "website": o.website,
        "products_services": o.products_services,
        "brand_guidelines": o.brand_guidelines,
        "default_timezone": o.default_timezone,
        "logo_url": o.logo_url,
        "created_at": o.created_at.isoformat(),
    }


@router.put("/current")
def update_current_organization(
    payload: OrganizationUpdateRequest,
    ctx: AuthContext = Depends(require_permission("org:write")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    o = ctx.organization
    for field in ["name", "industry", "website", "products_services", "brand_guidelines", "default_timezone", "logo_url"]:
        val = getattr(payload, field)
        if val is not None:
            setattr(o, field, val.strip() if isinstance(val, str) else val)
    record_audit_log(
        db,
        organization_id=o.id,
        user_id=ctx.user.id,
        action="organization.updated",
        resource_type="organization",
        resource_id=o.id,
    )
    db.commit()
    return get_current_organization(ctx)


@router.get("/team")
def list_team_members(
    ctx: AuthContext = Depends(require_permission("org:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rows = (
        db.query(Membership, User)
        .outerjoin(User, Membership.user_id == User.id)
        .filter(Membership.organization_id == ctx.organization.id, Membership.status != "removed")
        .order_by(Membership.created_at.asc())
        .all()
    )
    return {
        "members": [
            {
                "id": mem.id,
                "user_id": mem.user_id,
                "email": user.email if user else mem.invited_email,
                "full_name": user.full_name if user else "(Pending Invitation)",
                "role": mem.role,
                "status": mem.status,
                "created_at": mem.created_at.isoformat(),
            }
            for mem, user in rows
        ]
    }


@router.post("/team/invite", status_code=status.HTTP_201_CREATED)
def invite_team_member(
    payload: InviteMemberRequest,
    ctx: AuthContext = Depends(require_permission("team:manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    email_norm = payload.email.strip().lower()
    existing_user = db.query(User).filter(User.email == email_norm).first()
    if existing_user:
        existing_mem = (
            db.query(Membership)
            .filter(
                Membership.organization_id == ctx.organization.id,
                Membership.user_id == existing_user.id,
                Membership.status == "active",
            )
            .first()
        )
        if existing_mem:
            raise HTTPException(status_code=409, detail="User is already an active member of this organization.")

    invite_token = generate_opaque_token(24)
    mem = Membership(
        user_id=existing_user.id if existing_user else None,
        organization_id=ctx.organization.id,
        role=payload.role,
        status="invited",
        invited_email=email_norm,
        invite_token_hash=hash_token(invite_token),
    )
    db.add(mem)
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        action="team.member_invited",
        resource_type="membership",
        resource_id=mem.id,
        details={"email": email_norm, "role": payload.role},
    )
    db.commit()
    return {
        "id": mem.id,
        "invited_email": email_norm,
        "role": payload.role,
        "status": "invited",
        "dev_invite_token": invite_token if settings.ENVIRONMENT != "production" else None,
    }


@router.post("/team/accept-invite")
def accept_invite(
    payload: AcceptInviteRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    mem = (
        db.query(Membership)
        .filter(
            Membership.invite_token_hash == hash_token(payload.token),
            Membership.status == "invited",
        )
        .first()
    )
    if not mem:
        raise HTTPException(status_code=404, detail="Invitation token is invalid or already used.")
    if mem.invited_email and mem.invited_email.lower() != ctx.user.email.lower():
        raise HTTPException(status_code=403, detail="This invitation belongs to a different email address.")

    mem.user_id = ctx.user.id
    mem.status = "active"
    mem.invite_token_hash = None
    record_audit_log(
        db,
        organization_id=mem.organization_id,
        user_id=ctx.user.id,
        action="team.invite_accepted",
        resource_type="membership",
        resource_id=mem.id,
    )
    db.commit()
    return {"status": "active", "organization_id": mem.organization_id, "role": mem.role}


@router.patch("/team/{member_id}")
def update_member_role(
    member_id: str,
    payload: UpdateMemberRoleRequest,
    ctx: AuthContext = Depends(require_permission("team:manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    mem = (
        db.query(Membership)
        .filter(Membership.id == member_id, Membership.organization_id == ctx.organization.id)
        .first()
    )
    if not mem:
        raise HTTPException(status_code=404, detail="Team member not found.")
    old_role = mem.role
    mem.role = payload.role
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        action="team.role_changed",
        resource_type="membership",
        resource_id=mem.id,
        details={"old_role": old_role, "new_role": payload.role},
    )
    db.commit()
    return {"id": mem.id, "role": mem.role}


@router.delete("/team/{member_id}")
def remove_member(
    member_id: str,
    ctx: AuthContext = Depends(require_permission("team:manage")),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    mem = (
        db.query(Membership)
        .filter(Membership.id == member_id, Membership.organization_id == ctx.organization.id)
        .first()
    )
    if not mem:
        raise HTTPException(status_code=404, detail="Team member not found.")
    if mem.role == "owner":
        owners = (
            db.query(Membership)
            .filter(
                Membership.organization_id == ctx.organization.id,
                Membership.role == "owner",
                Membership.status == "active",
            )
            .count()
        )
        if owners <= 1:
            raise HTTPException(status_code=400, detail="Cannot remove the last organization owner.")
    mem.status = "removed"
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        action="team.member_removed",
        resource_type="membership",
        resource_id=mem.id,
    )
    db.commit()
    return {"status": "removed"}


@router.get("/audit-logs")
def get_audit_logs(
    limit: int = 50,
    ctx: AuthContext = Depends(require_permission("org:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.organization_id == ctx.organization.id)
        .order_by(AuditLog.created_at.desc())
        .limit(min(limit, 200))
        .all()
    )
    return {
        "logs": [
            {
                "id": l.id,
                "user_id": l.user_id,
                "action": l.action,
                "resource_type": l.resource_type,
                "resource_id": l.resource_id,
                "details": l.details_json,
                "created_at": l.created_at.isoformat(),
            }
            for l in logs
        ]
    }

