"""Autonomous agent execution, status polling, tool registry, and trace endpoints."""

from __future__ import annotations

import hashlib
import json
import sys
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query

CODE_DIR = Path(__file__).resolve().parents[2]
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from agent.orchestrator import CampaignAgentOrchestrator, build_default_registry
from agent.schemas import AgentSettingsConfig, CampaignAgentRequest
from api.database import (
    create_run_record,
    find_inflight_run,
    get_run,
    get_run_trace,
    list_runs,
    load_settings,
    save_completed_run,
    update_run_status,
)
from api.schemas.models import AgentRunAPIRequest


router = APIRouter(prefix="/api", tags=["Autonomous Agent"])


def _execute_and_persist(
    *,
    run_id: str,
    agent_req: CampaignAgentRequest,
    settings: AgentSettingsConfig,
) -> dict[str, Any]:
    update_run_status(run_id, status="running")
    try:
        orchestrator = CampaignAgentOrchestrator(settings=settings)
        result = orchestrator.run(agent_req, run_id=run_id, settings_override=settings)
        result_dict = result.model_dump()
        save_completed_run(result_dict)
        return result_dict
    except Exception as exc:
        update_run_status(run_id, status="failed", error=str(exc))
        raise


@router.get("/tools")
def list_tools() -> dict[str, Any]:
    registry = build_default_registry()
    return {"tools": registry.list_definitions()}


@router.post("/agent/run")
def run_agent(
    payload: AgentRunAPIRequest,
    background_tasks: BackgroundTasks,
) -> dict[str, Any]:
    settings = AgentSettingsConfig(**load_settings())
    req_data = payload.model_dump(exclude={"background"})
    agent_req = CampaignAgentRequest(**req_data)

    # Validate case_id if provided as scored ID or ensure campaign_id exists for custom requests
    orchestrator = CampaignAgentOrchestrator(settings=settings)
    if agent_req.case_id and agent_req.case_id not in orchestrator.requests_by_id and not agent_req.campaign_id:
        raise HTTPException(
            status_code=404,
            detail=f"Case '{agent_req.case_id}' not found. Provide a valid case_id or select a campaign_id.",
        )

    resolved_req, _, _ = orchestrator._resolve_request_and_data(agent_req)
    req_hash = hashlib.sha256(
        json.dumps(req_data, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()[:24]

    existing = find_inflight_run(req_hash)
    if existing:
        return {
            "run_id": existing["run_id"],
            "status": existing["status"],
            "deduplicated": True,
            "message": "An identical investigation is already in progress.",
        }

    run_id = f"run_{uuid.uuid4().hex[:12]}"
    create_run_record(
        run_id=run_id,
        case_id=resolved_req["case_id"],
        campaign_id=resolved_req["campaign_id"],
        request_hash=req_hash,
        request_payload=req_data,
        status="queued" if payload.background else "running",
    )

    if payload.background:
        background_tasks.add_task(
            _execute_and_persist,
            run_id=run_id,
            agent_req=agent_req,
            settings=settings,
        )
        return {
            "run_id": run_id,
            "case_id": resolved_req["case_id"],
            "campaign_id": resolved_req["campaign_id"],
            "status": "queued",
            "deduplicated": False,
        }

    result_dict = _execute_and_persist(
        run_id=run_id,
        agent_req=agent_req,
        settings=settings,
    )
    return result_dict


@router.get("/agent/runs")
def get_agent_runs(limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
    return {"runs": list_runs(limit=limit)}


@router.get("/agent/runs/{run_id}")
def get_agent_run(run_id: str) -> dict[str, Any]:
    run = get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Agent run '{run_id}' not found.")
    return run


@router.get("/agent/runs/{run_id}/trace")
def get_agent_run_trace(run_id: str) -> dict[str, Any]:
    run = get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Agent run '{run_id}' not found.")
    steps = get_run_trace(run_id)
    return {
        "run_id": run_id,
        "case_id": run["case_id"],
        "campaign_id": run["campaign_id"],
        "status": run["status"],
        "operating_mode": run.get("operating_mode"),
        "provider": run.get("provider"),
        "model_used": run.get("model_used"),
        "iterations": run.get("iterations"),
        "tool_calls_count": run.get("tool_calls_count"),
        "termination_reason": run.get("termination_reason"),
        "duration_ms": run.get("duration_ms"),
        "error": run.get("error"),
        "steps": steps,
    }

