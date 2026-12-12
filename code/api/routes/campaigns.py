"""Dashboard, campaigns, performance analytics, and A/B experiments endpoints."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query

CODE_DIR = Path(__file__).resolve().parents[2]
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from api.services.campaign_service import (
    get_campaign_detail,
    get_dashboard_summary,
    get_experiments_overview,
    get_performance_analytics,
    list_campaigns_and_cases,
)


router = APIRouter(prefix="/api", tags=["Campaigns & Analytics"])


@router.get("/dashboard")
def dashboard() -> dict[str, Any]:
    return get_dashboard_summary()


@router.get("/campaigns")
def campaigns(
    search: str = Query(default=""),
    objective: str = Query(default=""),
    campaign_id: str = Query(default=""),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    return list_campaigns_and_cases(
        search=search,
        objective=objective,
        campaign_id=campaign_id,
        limit=limit,
        offset=offset,
    )


@router.get("/campaigns/{campaign_id}")
def campaign_detail(campaign_id: str) -> dict[str, Any]:
    detail = get_campaign_detail(campaign_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Campaign '{campaign_id}' not found.")
    return detail


@router.get("/performance")
def performance() -> dict[str, Any]:
    return get_performance_analytics()


@router.get("/experiments")
def experiments() -> dict[str, Any]:
    return get_experiments_overview()

