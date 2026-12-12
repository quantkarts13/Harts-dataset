"""Multi-tenant Campaign CRUD, scopes, ads, and 9-tab detail endpoints."""

from __future__ import annotations

import sys
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.cache import cache
from ..core.config import COMPETITION_CODE_DIR
from ..core.permissions import AuthContext, require_permission
from ..db.session import get_db
from ..models.entities import (
    ABExperiment,
    AdVariant,
    AgentTask,
    Campaign,
    CampaignScope,
    CreativeAsset,
    EvidenceRecord,
)
from ..services.audit_service import record_audit_log
from ..services.billing_service import check_campaign_quota
from ..services.geo_service import resolve_coordinates


router = APIRouter(prefix="/campaigns", tags=["Campaigns"])


class CampaignCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    source_campaign_id: str | None = None
    description: str | None = None
    objective: Literal["cost_per_outcome", "max_confirmed_outcomes", "net_value"] = "cost_per_outcome"
    success_event: str = "fulfilled_order"
    secondary_metric: str | None = None
    secondary_operator: str | None = "<="
    secondary_limit_pct: float | None = None
    budget_usd: float = Field(default=500.0, ge=0.0)
    status: Literal["draft", "active", "paused", "archived"] = "active"
    as_of: str = "2026-12-31"
    decision_deadline: str | None = None
    target_audience: str | None = None
    brief_text: str | None = None


class CampaignUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    description: str | None = None
    objective: Literal["cost_per_outcome", "max_confirmed_outcomes", "net_value"] | None = None
    success_event: str | None = None
    secondary_metric: str | None = None
    secondary_operator: str | None = None
    secondary_limit_pct: float | None = None
    budget_usd: float | None = Field(default=None, ge=0.0)
    status: Literal["draft", "active", "paused", "archived"] | None = None
    as_of: str | None = None
    decision_deadline: str | None = None
    target_audience: str | None = None
    brief_text: str | None = None


class ScopeCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    country: str | None = "US"
    region: str | None = None
    platform: str | None = "Facebook"
    channel: str | None = "facebook_feed"
    device: str | None = "mobile"
    os: str | None = "iOS"
    language: str | None = "en-US"
    age_band: str | None = "25-44"
    eligible: bool = True
    max_spend_usd: float | None = Field(default=None, ge=0.0)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    radius_km: float = Field(default=25.0, ge=1.0, le=2000.0)


class AdCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    ad_copy: str | None = None
    cta: str | None = "Learn More"
    brand: str | None = None
    max_spend_usd: float | None = Field(default=None, ge=0.0)
    remaining_capacity: int | None = Field(default=None, ge=0)


def _serialize_campaign(c: Campaign) -> dict[str, Any]:
    return {
        "id": c.id,
        "organization_id": c.organization_id,
        "name": c.name,
        "source_campaign_id": c.source_campaign_id,
        "description": c.description,
        "objective": c.objective,
        "success_event": c.success_event,
        "secondary_metric": c.secondary_metric,
        "secondary_operator": c.secondary_operator,
        "secondary_limit_pct": c.secondary_limit_pct,
        "budget_usd": c.budget_usd,
        "allocated_budget_usd": c.allocated_budget_usd,
        "remaining_budget_usd": round(max(0.0, c.budget_usd - c.allocated_budget_usd), 2),
        "status": c.status,
        "as_of": c.as_of,
        "decision_deadline": c.decision_deadline,
        "target_audience": c.target_audience,
        "brief_text": c.brief_text,
        "created_at": c.created_at.isoformat(),
        "updated_at": c.updated_at.isoformat(),
    }


def _get_org_campaign(db: Session, org_id: str, campaign_id: str) -> Campaign:
    c = (
        db.query(Campaign)
        .filter(Campaign.id == campaign_id, Campaign.organization_id == org_id)
        .first()
    )
    if not c:
        raise HTTPException(status_code=404, detail="Campaign not found in your organization.")
    return c


@router.get("/catalog/competition-presets")
def get_competition_presets(ctx: AuthContext = Depends(require_permission("campaign:read"))) -> dict[str, Any]:
    if str(COMPETITION_CODE_DIR) not in sys.path:
        sys.path.insert(0, str(COMPETITION_CODE_DIR))
    from agent.engine_bridge import load_dataset_cached

    requests, data = load_dataset_cached()
    by_camp: dict[str, dict[str, Any]] = {}
    for req in requests:
        cid = req["campaign_id"]
        if cid not in by_camp:
            brief = data.get("briefs_by_campaign", {}).get(cid, {})
            title = cid
            if brief.get("content"):
                title = brief["content"].splitlines()[0].lstrip("# ").strip()
            by_camp[cid] = {
                "source_campaign_id": cid,
                "name": title,
                "objective": req["objective"],
                "success_event": req["success_event"],
                "secondary_metric": req.get("secondary_metric") or None,
                "secondary_operator": req.get("secondary_operator") or "<=",
                "secondary_limit_pct": float(req["secondary_limit_pct"]) if req.get("secondary_limit_pct") else None,
                "sample_budget_usd": float(req.get("budget_usd") or 200.0),
                "as_of": req["as_of"],
                "brief_text": brief.get("content", "")[:800],
            }
    return {"presets": sorted(by_camp.values(), key=lambda x: x["source_campaign_id"])}


@router.get("")
def list_campaigns(
    search: str = Query(default=""),
    status_filter: str = Query(default="", alias="status"),
    objective: str = Query(default=""),
    sort_by: Literal["created_at", "budget_usd", "name"] = Query(default="created_at"),
    sort_dir: Literal["asc", "desc"] = Query(default="desc"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    q = db.query(Campaign).filter(Campaign.organization_id == ctx.organization.id)
    if status_filter:
        q = q.filter(Campaign.status == status_filter)
    if objective:
        q = q.filter(Campaign.objective == objective)
    if search.strip():
        like = f"%{search.strip()}%"
        q = q.filter(Campaign.name.ilike(like) | Campaign.description.ilike(like) | Campaign.success_event.ilike(like))

    col = getattr(Campaign, sort_by)
    q = q.order_by(col.desc() if sort_dir == "desc" else col.asc())
    total = q.count()
    items = q.offset(offset).limit(limit).all()
    return {
        "total": total,
        "campaigns": [_serialize_campaign(c) for c in items],
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_campaign(
    payload: CampaignCreateRequest,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    check_campaign_quota(db, ctx.organization.id)
    campaign = Campaign(
        organization_id=ctx.organization.id,
        created_by=ctx.user.id,
        name=payload.name.strip(),
        source_campaign_id=payload.source_campaign_id,
        description=payload.description,
        objective=payload.objective,
        success_event=payload.success_event,
        secondary_metric=payload.secondary_metric,
        secondary_operator=payload.secondary_operator,
        secondary_limit_pct=payload.secondary_limit_pct,
        budget_usd=payload.budget_usd,
        status=payload.status,
        as_of=payload.as_of,
        decision_deadline=payload.decision_deadline,
        target_audience=payload.target_audience,
        brief_text=payload.brief_text,
    )
    db.add(campaign)
    db.flush()
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        action="campaign.created",
        resource_type="campaign",
        resource_id=campaign.id,
        details={"name": campaign.name, "budget_usd": campaign.budget_usd},
    )
    db.commit()
    cache.delete(f"org_dashboard:{ctx.organization.id}")
    return _serialize_campaign(campaign)


@router.get("/{campaign_id}")
def get_campaign_detail(
    campaign_id: str,
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    c = _get_org_campaign(db, ctx.organization.id, campaign_id)
    scopes = (
        db.query(CampaignScope)
        .filter(CampaignScope.campaign_id == c.id, CampaignScope.organization_id == ctx.organization.id)
        .all()
    )
    ads = (
        db.query(AdVariant)
        .filter(AdVariant.campaign_id == c.id, AdVariant.organization_id == ctx.organization.id)
        .all()
    )
    creatives = (
        db.query(CreativeAsset)
        .filter(CreativeAsset.campaign_id == c.id, CreativeAsset.organization_id == ctx.organization.id)
        .order_by(CreativeAsset.created_at.desc())
        .all()
    )
    evidence = (
        db.query(EvidenceRecord)
        .filter(EvidenceRecord.campaign_id == c.id, EvidenceRecord.organization_id == ctx.organization.id)
        .order_by(EvidenceRecord.created_at.desc())
        .all()
    )
    tasks = (
        db.query(AgentTask)
        .filter(AgentTask.campaign_id == c.id, AgentTask.organization_id == ctx.organization.id)
        .order_by(AgentTask.created_at.desc())
        .all()
    )
    experiments = (
        db.query(ABExperiment)
        .filter(ABExperiment.campaign_id == c.id, ABExperiment.organization_id == ctx.organization.id)
        .order_by(ABExperiment.created_at.desc())
        .all()
    )

    return {
        "campaign": _serialize_campaign(c),
        "scopes": [
            {
                "id": s.id,
                "name": s.name,
                "country": s.country,
                "region": s.region,
                "platform": s.platform,
                "channel": s.channel,
                "device": s.device,
                "os": s.os,
                "eligible": s.eligible,
                "max_spend_usd": s.max_spend_usd,
            }
            for s in scopes
        ],
        "ads": [
            {
                "id": a.id,
                "name": a.name,
                "ad_copy": a.ad_copy,
                "cta": a.cta,
                "brand": a.brand,
                "status": a.status,
                "max_spend_usd": a.max_spend_usd,
                "remaining_capacity": a.remaining_capacity,
            }
            for a in ads
        ],
        "creatives": [
            {
                "id": cr.id,
                "filename": cr.filename,
                "asset_type": cr.asset_type,
                "mime_type": cr.mime_type,
                "width": cr.width,
                "height": cr.height,
                "dominant_tone": cr.dominant_tone,
                "analysis": cr.analysis_json,
                "created_at": cr.created_at.isoformat(),
            }
            for cr in creatives
        ],
        "evidence": [
            {
                "id": ev.id,
                "source_type": ev.source_type,
                "source_ref_id": ev.source_ref_id,
                "title": ev.title,
                "summary": ev.summary,
                "metrics": ev.metrics_json,
                "effective_date": ev.effective_date,
                "verified": ev.verified,
            }
            for ev in evidence
        ],
        "agent_decisions": [
            {
                "id": t.id,
                "task_type": t.task_type,
                "user_request": t.user_request,
                "status": t.status,
                "operating_mode": t.operating_mode,
                "tools_selected": t.tools_selected_json,
                "result": t.result_json,
                "created_at": t.created_at.isoformat(),
            }
            for t in tasks
        ],
        "experiments": [
            {
                "id": ex.id,
                "name": ex.name,
                "hypothesis": ex.hypothesis,
                "status": ex.status,
                "control_arm": ex.control_arm,
                "treatment_arm": ex.treatment_arm,
                "varied_element": ex.varied_element,
                "primary_metric": ex.primary_metric,
                "estimated_cost_usd": ex.estimated_cost_usd,
                "results": ex.results_json,
            }
            for ex in experiments
        ],
    }


@router.put("/{campaign_id}")
def update_campaign(
    campaign_id: str,
    payload: CampaignUpdateRequest,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    c = _get_org_campaign(db, ctx.organization.id, campaign_id)
    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(c, field, val.strip() if isinstance(val, str) else val)
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        action="campaign.updated",
        resource_type="campaign",
        resource_id=c.id,
    )
    db.commit()
    return _serialize_campaign(c)


@router.post("/{campaign_id}/archive")
def archive_campaign(
    campaign_id: str,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    c = _get_org_campaign(db, ctx.organization.id, campaign_id)
    c.status = "archived"
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        action="campaign.archived",
        resource_type="campaign",
        resource_id=c.id,
    )
    db.commit()
    return _serialize_campaign(c)


@router.delete("/{campaign_id}")
def delete_campaign(
    campaign_id: str,
    ctx: AuthContext = Depends(require_permission("campaign:delete")),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    c = _get_org_campaign(db, ctx.organization.id, campaign_id)
    db.delete(c)
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        action="campaign.deleted",
        resource_type="campaign",
        resource_id=campaign_id,
    )
    db.commit()
    return {"status": "deleted"}


@router.post("/{campaign_id}/scopes", status_code=status.HTTP_201_CREATED)
def add_campaign_scope(
    campaign_id: str,
    payload: ScopeCreateRequest,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    c = _get_org_campaign(db, ctx.organization.id, campaign_id)
    lat, lon, wkt = resolve_coordinates(
        region=payload.region,
        latitude=payload.latitude,
        longitude=payload.longitude,
    )
    data = payload.model_dump()
    data["latitude"] = lat
    data["longitude"] = lon
    scope = CampaignScope(
        organization_id=ctx.organization.id,
        campaign_id=c.id,
        geom_wkt=wkt,
        **data,
    )
    db.add(scope)
    db.commit()
    return {"id": scope.id, "geom_wkt": wkt, **data}


@router.delete("/{campaign_id}/scopes/{scope_id}")
def delete_campaign_scope(
    campaign_id: str,
    scope_id: str,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    sc = (
        db.query(CampaignScope)
        .filter(
            CampaignScope.id == scope_id,
            CampaignScope.campaign_id == campaign_id,
            CampaignScope.organization_id == ctx.organization.id,
        )
        .first()
    )
    if not sc:
        raise HTTPException(status_code=404, detail="Scope not found.")
    db.delete(sc)
    db.commit()
    return {"status": "deleted"}


@router.post("/{campaign_id}/ads", status_code=status.HTTP_201_CREATED)
def add_campaign_ad(
    campaign_id: str,
    payload: AdCreateRequest,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    c = _get_org_campaign(db, ctx.organization.id, campaign_id)
    ad = AdVariant(
        organization_id=ctx.organization.id,
        campaign_id=c.id,
        **payload.model_dump(),
    )
    db.add(ad)
    db.commit()
    return {"id": ad.id, **payload.model_dump()}


@router.delete("/{campaign_id}/ads/{ad_id}")
def delete_campaign_ad(
    campaign_id: str,
    ad_id: str,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    ad = (
        db.query(AdVariant)
        .filter(
            AdVariant.id == ad_id,
            AdVariant.campaign_id == campaign_id,
            AdVariant.organization_id == ctx.organization.id,
        )
        .first()
    )
    if not ad:
        raise HTTPException(status_code=404, detail="Ad variant not found.")
    db.delete(ad)
    db.commit()
    return {"status": "deleted"}

