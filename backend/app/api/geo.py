"""Geospatial & PostGIS market targeting endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.permissions import AuthContext, require_permission
from ..db.session import get_db
from ..models.entities import CampaignScope
from ..services.geo_service import MARKET_COORDS, find_nearby_scopes, haversine_km, is_postgis_available


router = APIRouter(prefix="/geo", tags=["Geospatial & PostGIS"])


class OverlapCheckRequest(BaseModel):
    campaign_id: str | None = None
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    radius_km: float = Field(default=25.0, ge=1.0, le=2000.0)


@router.get("/markets")
def list_supported_markets(
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    scopes = (
        db.query(CampaignScope)
        .filter(CampaignScope.organization_id == ctx.organization.id)
        .all()
    )
    return {
        "postgis_enabled": is_postgis_available(db),
        "reference_markets": [
            {"market": k.title(), "latitude": v[0], "longitude": v[1]}
            for k, v in MARKET_COORDS.items()
        ],
        "organization_scopes": [
            {
                "id": s.id,
                "campaign_id": s.campaign_id,
                "name": s.name,
                "region": s.region,
                "latitude": s.latitude,
                "longitude": s.longitude,
                "radius_km": s.radius_km,
                "geom_wkt": s.geom_wkt,
            }
            for s in scopes
        ],
    }


@router.get("/nearby-scopes")
def nearby_scopes(
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
    max_distance_km: float = Query(default=150.0, ge=1.0, le=5000.0),
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return find_nearby_scopes(
        db,
        organization_id=ctx.organization.id,
        latitude=latitude,
        longitude=longitude,
        max_distance_km=max_distance_km,
    )


@router.post("/overlap-check")
def check_market_overlap(
    payload: OverlapCheckRequest,
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    q = db.query(CampaignScope).filter(
        CampaignScope.organization_id == ctx.organization.id,
        CampaignScope.latitude.is_not(None),
        CampaignScope.longitude.is_not(None),
    )
    if payload.campaign_id:
        q = q.filter(CampaignScope.campaign_id == payload.campaign_id)
    overlapping = []
    for sc in q.all():
        assert sc.latitude is not None and sc.longitude is not None
        dist = haversine_km(payload.latitude, payload.longitude, sc.latitude, sc.longitude)
        if dist <= (payload.radius_km + sc.radius_km):
            overlapping.append({
                "scope_id": sc.id,
                "name": sc.name,
                "region": sc.region,
                "distance_km": round(dist, 2),
                "combined_radius_km": round(payload.radius_km + sc.radius_km, 2),
            })
    return {
        "overlap_count": len(overlapping),
        "overlapping_scopes": overlapping,
    }

