"""Authentication, JWT + refresh token rotation, email verification, and password reset endpoints."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Response, status
from sqlalchemy.orm import Session

from ..core.config import settings
from ..core.permissions import ROLE_PERMISSIONS, AuthContext, get_auth_context
from ..core.security import (
    create_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_password,
)
from ..db.session import get_db
from ..models.entities import (
    AdVariant,
    Campaign,
    CampaignScope,
    EvidenceRecord,
    Membership,
    Organization,
    RefreshToken,
    User,
)
from ..schemas.auth import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    ResetPasswordRequest,
    UpdateProfileRequest,
    VerifyEmailRequest,
)
from ..services.audit_service import record_audit_log
from ..services.billing_service import ensure_org_subscription


router = APIRouter(prefix="/auth", tags=["Authentication"])


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "org"
    return f"{base}-{generate_opaque_token(3).lower()}"


def _issue_session_tokens(
    db: Session,
    response: Response,
    *,
    user: User,
    org_id: str,
    role: str,
    user_agent: str | None = None,
) -> dict[str, Any]:
    access_token = create_access_token(
        user_id=user.id,
        email=user.email,
        org_id=org_id,
        role=role,
    )
    raw_refresh = generate_opaque_token(32)
    refresh_row = RefreshToken(
        user_id=user.id,
        organization_id=org_id,
        token_hash=hash_token(raw_refresh),
        user_agent=(user_agent or "")[:250],
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.add(refresh_row)
    response.set_cookie(
        key="hr_refresh_token",
        value=raw_refresh,
        httponly=True,
        samesite="lax",
        secure=settings.ENVIRONMENT == "production",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
    )
    return {
        "access_token": access_token,
        "refresh_token": raw_refresh,
        "token_type": "bearer",
    }


def _seed_initial_org_campaigns(db: Session, *, org_id: str, user_id: str) -> None:
    """Seed 2 starter workspace campaigns linked to the competition archive so new orgs can immediately run analyses."""
    c1 = Campaign(
        organization_id=org_id,
        created_by=user_id,
        name="Starbucks App First Order (Seattle & Boston)",
        source_campaign_id="campaign_03",
        description="Get adult iPhone users to install the app and complete a paid, fulfilled first in-app order.",
        objective="cost_per_outcome",
        success_event="fulfilled_first_in_app_order",
        secondary_metric="seven_day_uninstall_rate",
        secondary_operator="<=",
        secondary_limit_pct=10.0,
        budget_usd=580.0,
        allocated_budget_usd=0.0,
        status="active",
        as_of="2026-06-02",
        target_audience="Adults with iOS devices in Seattle and Boston",
        brief_text="Focus on mobile order-ahead convenience while keeping 7-day uninstall rate <= 10%.",
    )
    c2 = Campaign(
        organization_id=org_id,
        created_by=user_id,
        name="Target Apple Gifting Window",
        source_campaign_id="campaign_02",
        description="Maximize net fulfilled units of featured Apple products during December gifting.",
        objective="net_value",
        success_event="net_fulfilled_featured_apple_unit",
        secondary_metric="late_gift_fulfillment_rate",
        secondary_operator="<=",
        secondary_limit_pct=6.0,
        budget_usd=650.0,
        allocated_budget_usd=0.0,
        status="active",
        as_of="2026-12-16",
        target_audience="Holiday shoppers in Twin Cities & Chicago",
        brief_text="Maximize net contribution while keeping late gift fulfillment <= 6%.",
    )
    db.add_all([c1, c2])
    db.flush()

    db.add_all([
        CampaignScope(
            organization_id=org_id,
            campaign_id=c1.id,
            name="Boston iOS Feed",
            country="US",
            region="Boston",
            platform="Facebook",
            channel="facebook_feed",
            device="mobile",
            os="iOS",
            eligible=True,
            max_spend_usd=280.0,
            latitude=42.3601,
            longitude=-71.0589,
            radius_km=30.0,
            geom_wkt="POINT(-71.0589 42.3601)",
        ),
        CampaignScope(
            organization_id=org_id,
            campaign_id=c1.id,
            name="Seattle iOS Feed",
            country="US",
            region="Seattle",
            platform="Instagram",
            channel="instagram_reels",
            device="mobile",
            os="iOS",
            eligible=True,
            max_spend_usd=300.0,
            latitude=47.6062,
            longitude=-122.3321,
            radius_km=30.0,
            geom_wkt="POINT(-122.3321 47.6062)",
        ),
        AdVariant(
            organization_id=org_id,
            campaign_id=c1.id,
            name="ad_12 · Order Ahead Copy",
            ad_copy="Skip the morning line. Order ahead in the app and pick up at your nearest store.",
            cta="Install Now",
            brand="Starbucks",
            max_spend_usd=180.0,
        ),
        AdVariant(
            organization_id=org_id,
            campaign_id=c1.id,
            name="ad_13 · App Pickup Video",
            ad_copy="On a tight break? Order in the app and choose your pickup time.",
            cta="Install Now",
            brand="Starbucks",
            max_spend_usd=220.0,
        ),
        EvidenceRecord(
            organization_id=org_id,
            campaign_id=c1.id,
            source_type="brief",
            source_ref_id="campaign_03",
            title="Campaign Brief: Starbucks App Order",
            summary="Primary metric: cost per first fulfilled in-app order; 7-day uninstall guardrail <= 10%.",
            metrics_json={"budget_usd": 580, "secondary_limit_pct": 10.0},
            effective_date="2026-06-05",
            verified=True,
        ),
    ])


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    response: Response,
    user_agent: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    email_norm = payload.email.strip().lower()
    if "@" not in email_norm:
        raise HTTPException(status_code=400, detail="Please provide a valid email address.")
    if db.query(User).filter(User.email == email_norm).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    verify_token = generate_opaque_token(24)
    user = User(
        email=email_norm,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        is_verified=False,
        verification_token_hash=hash_token(verify_token),
    )
    db.add(user)
    db.flush()

    org = Organization(
        name=payload.organization_name.strip(),
        slug=_slugify(payload.organization_name),
        industry=payload.industry,
    )
    db.add(org)
    db.flush()

    membership = Membership(
        user_id=user.id,
        organization_id=org.id,
        role="owner",
        status="active",
    )
    db.add(membership)
    ensure_org_subscription(db, org.id)
    if payload.seed_demo_campaigns:
        _seed_initial_org_campaigns(db, org_id=org.id, user_id=user.id)

    record_audit_log(
        db,
        organization_id=org.id,
        user_id=user.id,
        action="user.registered",
        resource_type="organization",
        resource_id=org.id,
        details={"email": email_norm},
    )

    tokens = _issue_session_tokens(
        db,
        response,
        user=user,
        org_id=org.id,
        role="owner",
        user_agent=user_agent,
    )
    db.commit()

    return {
        **tokens,
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "is_verified": user.is_verified,
        },
        "organization": {
            "id": org.id,
            "name": org.name,
            "slug": org.slug,
            "role": "owner",
        },
        "dev_verification_token": verify_token if settings.ENVIRONMENT != "production" else None,
    }


@router.post("/login")
def login(
    payload: LoginRequest,
    response: Response,
    user_agent: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    email_norm = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email_norm).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")

    q = db.query(Membership).filter(Membership.user_id == user.id, Membership.status == "active")
    if payload.organization_id:
        membership = q.filter(Membership.organization_id == payload.organization_id).first()
    else:
        membership = q.order_by(Membership.created_at.asc()).first()

    if not membership:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No active organization membership found.")

    org = db.query(Organization).filter(Organization.id == membership.organization_id).first()
    assert org is not None

    tokens = _issue_session_tokens(
        db,
        response,
        user=user,
        org_id=org.id,
        role=membership.role,
        user_agent=user_agent,
    )
    record_audit_log(
        db,
        organization_id=org.id,
        user_id=user.id,
        action="user.logged_in",
        resource_type="user",
        resource_id=user.id,
    )
    db.commit()

    return {
        **tokens,
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "is_verified": user.is_verified,
            "avatar_url": user.avatar_url,
        },
        "organization": {
            "id": org.id,
            "name": org.name,
            "slug": org.slug,
            "role": membership.role,
        },
    }


@router.post("/refresh")
def refresh_session(
    payload: RefreshRequest,
    response: Response,
    hr_refresh_token: str | None = Cookie(default=None),
    user_agent: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    raw_token = payload.refresh_token or hr_refresh_token
    if not raw_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token missing.")

    token_row = db.query(RefreshToken).filter(RefreshToken.token_hash == hash_token(raw_token)).first()
    now = datetime.now(timezone.utc)
    if not token_row or token_row.revoked_at is not None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token revoked or invalid.")
    exp = token_row.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < now:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired.")

    user = db.query(User).filter(User.id == token_row.user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found.")

    target_org_id = payload.organization_id or token_row.organization_id
    membership = (
        db.query(Membership)
        .filter(
            Membership.user_id == user.id,
            Membership.organization_id == target_org_id,
            Membership.status == "active",
        )
        .first()
    )
    if not membership:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Organization access denied.")

    # Rotate: revoke old refresh token and issue a fresh pair
    token_row.revoked_at = now
    tokens = _issue_session_tokens(
        db,
        response,
        user=user,
        org_id=membership.organization_id,
        role=membership.role,
        user_agent=user_agent,
    )
    db.commit()
    return tokens


@router.post("/logout")
def logout(
    response: Response,
    payload: RefreshRequest | None = None,
    hr_refresh_token: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    raw = (payload.refresh_token if payload else None) or hr_refresh_token
    if raw:
        row = db.query(RefreshToken).filter(RefreshToken.token_hash == hash_token(raw)).first()
        if row and row.revoked_at is None:
            row.revoked_at = datetime.now(timezone.utc)
            db.commit()
    response.delete_cookie("hr_refresh_token")
    return {"status": "logged_out"}


@router.post("/verify-email")
def verify_email(payload: VerifyEmailRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    user = db.query(User).filter(User.verification_token_hash == hash_token(payload.token)).first()
    if not user:
        raise HTTPException(status_code=400, detail="Invalid or expired verification token.")
    user.is_verified = True
    user.verification_token_hash = None
    db.commit()
    return {"status": "verified", "email": user.email}


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    email_norm = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email_norm).first()
    dev_token = None
    if user:
        raw_reset = generate_opaque_token(24)
        user.reset_token_hash = hash_token(raw_reset)
        user.reset_token_expires_at = datetime.now(timezone.utc) + timedelta(hours=1)
        db.commit()
        if settings.ENVIRONMENT != "production":
            dev_token = raw_reset
    return {
        "message": "If an account with that email exists, a password reset link has been generated.",
        "dev_reset_token": dev_token,
    }


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)) -> dict[str, str]:
    user = db.query(User).filter(User.reset_token_hash == hash_token(payload.token)).first()
    now = datetime.now(timezone.utc)
    if not user or not user.reset_token_expires_at:
        raise HTTPException(status_code=400, detail="Invalid or expired reset token.")
    exp = user.reset_token_expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < now:
        raise HTTPException(status_code=400, detail="Password reset token has expired.")

    user.password_hash = hash_password(payload.new_password)
    user.reset_token_hash = None
    user.reset_token_expires_at = None
    db.commit()
    return {"status": "password_reset_complete"}


@router.get("/me")
def get_me(ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)) -> dict[str, Any]:
    memberships = (
        db.query(Membership, Organization)
        .join(Organization, Membership.organization_id == Organization.id)
        .filter(Membership.user_id == ctx.user.id, Membership.status == "active")
        .all()
    )
    return {
        "user": {
            "id": ctx.user.id,
            "email": ctx.user.email,
            "full_name": ctx.user.full_name,
            "avatar_url": ctx.user.avatar_url,
            "is_verified": ctx.user.is_verified,
            "created_at": ctx.user.created_at.isoformat(),
        },
        "organization": {
            "id": ctx.organization.id,
            "name": ctx.organization.name,
            "slug": ctx.organization.slug,
            "industry": ctx.organization.industry,
            "default_timezone": ctx.organization.default_timezone,
            "role": ctx.role,
            "permissions": sorted(ROLE_PERMISSIONS.get(ctx.role, set())),
        },
        "organizations": [
            {
                "id": org.id,
                "name": org.name,
                "slug": org.slug,
                "role": mem.role,
            }
            for mem, org in memberships
        ],
    }


@router.put("/me")
def update_profile(
    payload: UpdateProfileRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if payload.full_name is not None:
        ctx.user.full_name = payload.full_name.strip()
    if payload.avatar_url is not None:
        ctx.user.avatar_url = payload.avatar_url.strip() or None
    db.commit()
    return {
        "id": ctx.user.id,
        "email": ctx.user.email,
        "full_name": ctx.user.full_name,
        "avatar_url": ctx.user.avatar_url,
    }


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    if not verify_password(payload.current_password, ctx.user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    ctx.user.password_hash = hash_password(payload.new_password)
    db.commit()
    return {"status": "password_updated"}


@router.get("/sessions")
def list_sessions(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    tokens = (
        db.query(RefreshToken)
        .filter(RefreshToken.user_id == ctx.user.id, RefreshToken.revoked_at.is_(None))
        .order_by(RefreshToken.created_at.desc())
        .all()
    )
    return {
        "sessions": [
            {
                "id": t.id,
                "user_agent": t.user_agent,
                "organization_id": t.organization_id,
                "created_at": t.created_at.isoformat(),
                "expires_at": t.expires_at.isoformat(),
            }
            for t in tokens
        ]
    }


@router.delete("/sessions/{session_id}")
def revoke_session(
    session_id: str,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    token_row = (
        db.query(RefreshToken)
        .filter(RefreshToken.id == session_id, RefreshToken.user_id == ctx.user.id)
        .first()
    )
    if not token_row:
        raise HTTPException(status_code=404, detail="Session not found.")
    token_row.revoked_at = datetime.now(timezone.utc)
    db.commit()
    return {"status": "revoked"}
