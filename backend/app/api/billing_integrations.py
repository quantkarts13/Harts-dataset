"""Isolated B2B Subscription Billing (Stripe + Development Mode) and Integrations endpoints."""

from __future__ import annotations

import hashlib
import hmac
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.config import settings
from ..core.permissions import AuthContext, require_permission
from ..db.session import get_db
from ..models.entities import Integration, Invoice
from ..services.audit_service import record_audit_log
from ..services.billing_service import PLAN_CATALOG, change_plan, ensure_org_subscription


router = APIRouter(tags=["Billing & Integrations"])


class SubscribeRequest(BaseModel):
    plan: Literal["starter", "growth", "enterprise"]


class IntegrationCreateRequest(BaseModel):
    provider: Literal["meta_ads", "google_ads", "ollama_local", "webhook", "slack"]
    display_name: str = Field(min_length=2, max_length=128)
    config: dict[str, Any] = Field(default_factory=dict)


@router.get("/billing/plans")
def get_plans() -> dict[str, Any]:
    return {
        "billing_mode": "stripe" if settings.STRIPE_SECRET_KEY else "development",
        "plans": [
            {"id": pid, **spec}
            for pid, spec in PLAN_CATALOG.items()
        ],
    }


@router.get("/billing/subscription")
def get_subscription(
    ctx: AuthContext = Depends(require_permission("org:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sub = ensure_org_subscription(db, ctx.organization.id)
    db.commit()
    return {
        "id": sub.id,
        "plan": sub.plan,
        "status": sub.status,
        "billing_mode": sub.billing_mode,
        "monthly_price_usd": sub.monthly_price_usd,
        "campaign_limit": sub.campaign_limit,
        "agent_runs_limit": sub.agent_runs_limit,
        "agent_runs_used": sub.agent_runs_used,
        "current_period_end": sub.current_period_end.isoformat() if sub.current_period_end else None,
        "development_notice": (
            None
            if sub.billing_mode == "stripe"
            else "Development billing mode active (no Stripe keys configured; no real card charges occur)."
        ),
    }


@router.post("/billing/subscribe")
def subscribe_plan(
    payload: SubscribeRequest,
    ctx: AuthContext = Depends(require_permission("billing:manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sub, invoice = change_plan(db, organization_id=ctx.organization.id, new_plan=payload.plan)
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        action="billing.plan_changed",
        resource_type="subscription",
        resource_id=sub.id,
        details={"plan": sub.plan, "billing_mode": sub.billing_mode},
    )
    db.commit()
    return {
        "plan": sub.plan,
        "status": sub.status,
        "billing_mode": sub.billing_mode,
        "monthly_price_usd": sub.monthly_price_usd,
        "campaign_limit": sub.campaign_limit,
        "agent_runs_limit": sub.agent_runs_limit,
        "invoice_id": invoice.id if invoice else None,
    }


@router.post("/billing/cancel")
def cancel_subscription(
    ctx: AuthContext = Depends(require_permission("billing:manage")),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    sub = ensure_org_subscription(db, ctx.organization.id)
    sub.status = "cancelled"
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        action="billing.cancelled",
        resource_type="subscription",
        resource_id=sub.id,
    )
    db.commit()
    return {"status": "cancelled"}


@router.get("/billing/invoices")
def list_invoices(
    ctx: AuthContext = Depends(require_permission("org:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rows = (
        db.query(Invoice)
        .filter(Invoice.organization_id == ctx.organization.id)
        .order_by(Invoice.created_at.desc())
        .all()
    )
    return {
        "invoices": [
            {
                "id": inv.id,
                "amount_usd": inv.amount_usd,
                "status": inv.status,
                "period_label": inv.period_label,
                "description": inv.description,
                "created_at": inv.created_at.isoformat(),
            }
            for inv in rows
        ]
    }


@router.post("/billing/webhook")
async def stripe_webhook(
    request: Request,
    stripe_signature: str | None = Header(default=None, alias="Stripe-Signature"),
) -> dict[str, str]:
    if not settings.STRIPE_WEBHOOK_SECRET:
        raise HTTPException(
            status_code=501,
            detail="Stripe webhook secret not configured; running in development billing mode.",
        )
    raw_body = await request.body()
    expected = hmac.new(
        settings.STRIPE_WEBHOOK_SECRET.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    if not stripe_signature or not hmac.compare_digest(expected, stripe_signature):
        raise HTTPException(status_code=400, detail="Invalid Stripe webhook signature.")
    return {"received": "true"}


@router.get("/integrations")
def list_integrations(
    ctx: AuthContext = Depends(require_permission("org:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rows = (
        db.query(Integration)
        .filter(Integration.organization_id == ctx.organization.id)
        .order_by(Integration.created_at.desc())
        .all()
    )
    sanitized = []
    for row in rows:
        safe_cfg = {
            k: ("***" if "secret" in k.lower() or "token" in k.lower() or "key" in k.lower() else v)
            for k, v in (row.config_json or {}).items()
        }
        sanitized.append({
            "id": row.id,
            "provider": row.provider,
            "display_name": row.display_name,
            "status": row.status,
            "config": safe_cfg,
            "created_at": row.created_at.isoformat(),
        })
    return {"integrations": sanitized}


@router.post("/integrations", status_code=status.HTTP_201_CREATED)
def connect_integration(
    payload: IntegrationCreateRequest,
    ctx: AuthContext = Depends(require_permission("integration:manage")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    item = Integration(
        organization_id=ctx.organization.id,
        provider=payload.provider,
        display_name=payload.display_name.strip(),
        status="connected",
        config_json=payload.config,
    )
    db.add(item)
    db.flush()
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        action="integration.connected",
        resource_type="integration",
        resource_id=item.id,
        details={"provider": payload.provider},
    )
    db.commit()
    return {"id": item.id, "provider": item.provider, "status": item.status}


@router.delete("/integrations/{integration_id}")
def disconnect_integration(
    integration_id: str,
    ctx: AuthContext = Depends(require_permission("integration:manage")),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    item = (
        db.query(Integration)
        .filter(Integration.id == integration_id, Integration.organization_id == ctx.organization.id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="Integration not found.")
    db.delete(item)
    db.commit()
    return {"status": "disconnected"}

