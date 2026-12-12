"""Isolated subscription, plan limit enforcement, and billing service."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from ..core.config import settings
from ..models.entities import Campaign, Invoice, Subscription


PLAN_CATALOG: dict[str, dict[str, Any]] = {
    "starter": {
        "name": "Starter",
        "monthly_price_usd": 0.0,
        "campaign_limit": 10,
        "agent_runs_limit": 50,
        "features": [
            "Up to 10 active campaigns",
            "50 AI agent runs / month",
            "Deterministic budget engine & evidence explorer",
            "CSV report exports",
        ],
    },
    "growth": {
        "name": "Growth",
        "monthly_price_usd": 79.0,
        "campaign_limit": 50,
        "agent_runs_limit": 500,
        "features": [
            "Up to 50 active campaigns",
            "500 AI agent runs / month",
            "Creative Intelligence media analysis",
            "A/B experiment planner & PDF/CSV reports",
            "Team collaboration (up to 15 seats)",
        ],
    },
    "enterprise": {
        "name": "Enterprise",
        "monthly_price_usd": 299.0,
        "campaign_limit": 1000,
        "agent_runs_limit": 10000,
        "features": [
            "Up to 1,000 campaigns",
            "10,000 AI agent runs / month",
            "Custom integrations & webhook automation",
            "Full RBAC & organization audit trails",
            "Priority support",
        ],
    },
}


def ensure_org_subscription(db: Session, organization_id: str) -> Subscription:
    sub = db.query(Subscription).filter(Subscription.organization_id == organization_id).first()
    if sub:
        return sub
    plan_info = PLAN_CATALOG["starter"]
    sub = Subscription(
        organization_id=organization_id,
        plan="starter",
        status="active",
        billing_mode="stripe" if settings.STRIPE_SECRET_KEY else "development",
        monthly_price_usd=plan_info["monthly_price_usd"],
        campaign_limit=plan_info["campaign_limit"],
        agent_runs_limit=plan_info["agent_runs_limit"],
        agent_runs_used=0,
        current_period_end=datetime.now(timezone.utc) + timedelta(days=30),
    )
    db.add(sub)
    db.flush()
    return sub


def check_campaign_quota(db: Session, organization_id: str) -> None:
    sub = ensure_org_subscription(db, organization_id)
    active_count = (
        db.query(Campaign)
        .filter(Campaign.organization_id == organization_id, Campaign.status != "archived")
        .count()
    )
    if active_count >= sub.campaign_limit:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                f"Organization reached its '{sub.plan}' plan campaign limit ({sub.campaign_limit}). "
                "Upgrade your subscription plan in Billing to add more campaigns."
            ),
        )


def check_and_increment_agent_quota(db: Session, organization_id: str) -> Subscription:
    sub = ensure_org_subscription(db, organization_id)
    if sub.status == "cancelled":
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail="Subscription is cancelled. Reactivate a plan in Billing to run the AI agent.",
        )
    if sub.agent_runs_used >= sub.agent_runs_limit:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                f"Monthly agent execution limit reached ({sub.agent_runs_used}/{sub.agent_runs_limit}) "
                f"for the '{sub.plan}' plan."
            ),
        )
    sub.agent_runs_used += 1
    return sub


def change_plan(
    db: Session,
    *,
    organization_id: str,
    new_plan: str,
) -> tuple[Subscription, Invoice | None]:
    if new_plan not in PLAN_CATALOG:
        raise HTTPException(status_code=400, detail=f"Unknown plan '{new_plan}'.")

    sub = ensure_org_subscription(db, organization_id)
    spec = PLAN_CATALOG[new_plan]
    is_stripe = bool(settings.STRIPE_SECRET_KEY)

    sub.plan = new_plan
    sub.status = "active"
    sub.billing_mode = "stripe" if is_stripe else "development"
    sub.monthly_price_usd = spec["monthly_price_usd"]
    sub.campaign_limit = spec["campaign_limit"]
    sub.agent_runs_limit = spec["agent_runs_limit"]
    sub.current_period_end = datetime.now(timezone.utc) + timedelta(days=30)

    invoice = None
    if spec["monthly_price_usd"] > 0:
        invoice = Invoice(
            organization_id=organization_id,
            subscription_id=sub.id,
            amount_usd=spec["monthly_price_usd"],
            status="pending_stripe_checkout" if is_stripe else "dev_simulated_no_charge",
            period_label=datetime.now(timezone.utc).strftime("%Y-%m"),
            description=f"{spec['name']} Plan ({'Stripe' if is_stripe else 'Development Billing Mode - No real payment processed'})",
        )
        db.add(invoice)

    return sub, invoice

