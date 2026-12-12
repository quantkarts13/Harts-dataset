"""A/B Comparisons and Experiments management endpoints."""

from __future__ import annotations

import sys
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.config import COMPETITION_CODE_DIR
from ..core.permissions import AuthContext, require_permission
from ..db.session import get_db
from ..models.entities import ABExperiment, AdVariant, Campaign
from ..services.audit_service import record_audit_log


router = APIRouter(tags=["Comparisons & Experiments"])


class ExperimentCreateRequest(BaseModel):
    campaign_id: str | None = None
    name: str = Field(min_length=2, max_length=255)
    hypothesis: str = Field(min_length=4)
    control_arm: str = Field(min_length=1, max_length=255)
    treatment_arm: str = Field(min_length=1, max_length=255)
    varied_element: str = Field(min_length=1, max_length=255)
    held_fixed: str = Field(min_length=1)
    primary_metric: str = "cost_per_outcome"
    secondary_metric: str | None = None
    estimated_cost_usd: float | None = Field(default=None, ge=0.0)


class ExperimentUpdateRequest(BaseModel):
    status: Literal["proposed", "running", "completed", "pending"] | None = None
    results: dict[str, Any] | None = None


class AdCompareRequest(BaseModel):
    campaign_id: str
    ad_ids: list[str] = Field(min_length=2)


@router.get("/experiments")
def list_experiments(
    campaign_id: str | None = Query(default=None),
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    q = db.query(ABExperiment).filter(ABExperiment.organization_id == ctx.organization.id)
    if campaign_id:
        q = q.filter(ABExperiment.campaign_id == campaign_id)
    items = q.order_by(ABExperiment.created_at.desc()).all()

    # Also surface historical archive comparisons from competition dataset as read-only reference
    if str(COMPETITION_CODE_DIR) not in sys.path:
        sys.path.insert(0, str(COMPETITION_CODE_DIR))
    from api.services.campaign_service import get_experiments_overview

    archive = get_experiments_overview()
    return {
        "organization_experiments": [
            {
                "id": ex.id,
                "campaign_id": ex.campaign_id,
                "name": ex.name,
                "hypothesis": ex.hypothesis,
                "status": ex.status,
                "control_arm": ex.control_arm,
                "treatment_arm": ex.treatment_arm,
                "varied_element": ex.varied_element,
                "held_fixed": ex.held_fixed,
                "primary_metric": ex.primary_metric,
                "secondary_metric": ex.secondary_metric,
                "estimated_cost_usd": ex.estimated_cost_usd,
                "results": ex.results_json,
                "created_at": ex.created_at.isoformat(),
            }
            for ex in items
        ],
        "archive_experiments": archive.get("analyzed_experiments", [])[:30],
    }


@router.post("/experiments", status_code=status.HTTP_201_CREATED)
def create_experiment(
    payload: ExperimentCreateRequest,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if payload.campaign_id:
        camp = (
            db.query(Campaign)
            .filter(Campaign.id == payload.campaign_id, Campaign.organization_id == ctx.organization.id)
            .first()
        )
        if not camp:
            raise HTTPException(status_code=404, detail="Campaign not found in your organization.")

    ex = ABExperiment(
        organization_id=ctx.organization.id,
        campaign_id=payload.campaign_id,
        name=payload.name.strip(),
        hypothesis=payload.hypothesis.strip(),
        status="proposed",
        control_arm=payload.control_arm,
        treatment_arm=payload.treatment_arm,
        varied_element=payload.varied_element,
        held_fixed=payload.held_fixed,
        primary_metric=payload.primary_metric,
        secondary_metric=payload.secondary_metric,
        estimated_cost_usd=payload.estimated_cost_usd,
        results_json={"statistical_significance": "not_established_pending_run"},
    )
    db.add(ex)
    db.flush()
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        action="experiment.created",
        resource_type="ab_experiment",
        resource_id=ex.id,
    )
    db.commit()
    return {"id": ex.id, "name": ex.name, "status": ex.status}


@router.patch("/experiments/{experiment_id}")
def update_experiment(
    experiment_id: str,
    payload: ExperimentUpdateRequest,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ex = (
        db.query(ABExperiment)
        .filter(ABExperiment.id == experiment_id, ABExperiment.organization_id == ctx.organization.id)
        .first()
    )
    if not ex:
        raise HTTPException(status_code=404, detail="Experiment not found.")
    if payload.status:
        ex.status = payload.status
    if payload.results is not None:
        ex.results_json = payload.results
    db.commit()
    return {"id": ex.id, "status": ex.status, "results": ex.results_json}


@router.post("/comparisons/ads")
def compare_advertisements(
    payload: AdCompareRequest,
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    camp = (
        db.query(Campaign)
        .filter(Campaign.id == payload.campaign_id, Campaign.organization_id == ctx.organization.id)
        .first()
    )
    if not camp:
        raise HTTPException(status_code=404, detail="Campaign not found in your organization.")

    ads = (
        db.query(AdVariant)
        .filter(
            AdVariant.organization_id == ctx.organization.id,
            AdVariant.campaign_id == camp.id,
            AdVariant.id.in_(payload.ad_ids),
        )
        .all()
    )
    if len(ads) < 2:
        raise HTTPException(status_code=400, detail="Select at least 2 valid ad variants from the campaign.")

    comparison = [
        {
            "ad_id": a.id,
            "name": a.name,
            "cta": a.cta,
            "brand": a.brand,
            "copy_length": len(a.ad_copy or ""),
            "ad_copy": a.ad_copy,
            "max_spend_usd": a.max_spend_usd,
            "remaining_capacity": a.remaining_capacity,
            "status": a.status,
        }
        for a in ads
    ]
    return {
        "campaign_id": camp.id,
        "campaign_name": camp.name,
        "ads_compared": comparison,
        "statistical_note": (
            "Side-by-side creative and limit comparison complete. "
            "Statistical significance requires settled two-arm delivery counts; none fabricated."
        ),
    }

