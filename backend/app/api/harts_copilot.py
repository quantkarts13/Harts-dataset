"""API Router for Harts Copilot (Hybrid Gemini + Local Ollama, Human-in-the-Loop)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.permissions import AuthContext, require_permission
from ..db.session import get_db
from ..models.harts_entities import HartsCopilotPlan
from ..services import harts_copilot as copilot
from ..services import harts_llm_router as llm_router

router = APIRouter(prefix="/harts/copilot", tags=["Harts Copilot"])


class CopilotSuggestRequest(BaseModel):
    dataset_id: str
    prompt: str = Field(..., min_length=2)
    schema_only: bool = True
    mode_override: str | None = Field(default=None, pattern="^(auto|gemini|ollama|deterministic)$")


class CopilotAcceptRequest(BaseModel):
    edited_payload: dict[str, Any] | None = None
    note: str | None = None


class CopilotRejectRequest(BaseModel):
    note: str | None = None


def _serialize_plan(p: HartsCopilotPlan) -> dict[str, Any]:
    return {
        "plan_id": p.id,
        "dataset_id": p.dataset_id,
        "dataset_version_id": p.dataset_version_id,
        "contract_version": p.contract_version,
        "user_prompt": p.user_prompt,
        "action_type": p.action_type,
        "summary": p.summary,
        "rationale": p.rationale,
        "risk_level": p.risk_level,
        "requires_permission": p.requires_permission,
        "privacy_scope": p.privacy_scope,
        "provider_used": p.provider_used,
        "model_used": p.model_used,
        "fallback_reason": p.fallback_reason,
        "latency_ms": p.latency_ms,
        "diff_preview": p.diff_preview_json,
        "action_payload": p.action_payload_json,
        "plan_hash": p.plan_hash,
        "approval_request_id": p.approval_request_id,
        "rollback_version_id": p.rollback_version_id,
        "execution_result": p.execution_result_json,
        "status": p.status,
        "decision_note": p.decision_note,
        "created_at": p.created_at.isoformat(),
        "decided_at": p.decided_at.isoformat() if p.decided_at else None,
    }


@router.get("/status")
def copilot_status(_: AuthContext = Depends(require_permission("campaign:read"))):
    return llm_router.get_copilot_provider_status()


@router.post("/suggest")
def suggest_action(
    payload: CopilotSuggestRequest,
    ctx: AuthContext = Depends(require_permission("agent:run")),
    db: Session = Depends(get_db),
):
    try:
        plan = copilot.propose_action(
            db,
            org_id=ctx.organization.id,
            user_id=ctx.user.id,
            dataset_id=payload.dataset_id,
            prompt=payload.prompt,
            schema_only=payload.schema_only,
            mode_override=payload.mode_override,
        )
        db.commit()
        return _serialize_plan(plan)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/actions/{plan_id}/accept")
def accept_action(
    plan_id: str,
    payload: CopilotAcceptRequest,
    ctx: AuthContext = Depends(require_permission("agent:approve")),
    db: Session = Depends(get_db),
):
    try:
        plan = copilot.accept_and_execute_plan(
            db,
            org_id=ctx.organization.id,
            user_id=ctx.user.id,
            plan_id=plan_id,
            edited_payload=payload.edited_payload,
            note=payload.note,
        )
        db.commit()
        return _serialize_plan(plan)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/actions/{plan_id}/reject")
def reject_action(
    plan_id: str,
    payload: CopilotRejectRequest,
    ctx: AuthContext = Depends(require_permission("agent:approve")),
    db: Session = Depends(get_db),
):
    try:
        plan = copilot.reject_plan(
            db,
            org_id=ctx.organization.id,
            user_id=ctx.user.id,
            plan_id=plan_id,
            note=payload.note,
        )
        db.commit()
        return _serialize_plan(plan)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/actions/{plan_id}/rollback")
def rollback_action(
    plan_id: str,
    ctx: AuthContext = Depends(require_permission("agent:approve")),
    db: Session = Depends(get_db),
):
    try:
        res = copilot.rollback_plan(
            db,
            org_id=ctx.organization.id,
            user_id=ctx.user.id,
            plan_id=plan_id,
        )
        db.commit()
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/history")
def copilot_history(
    dataset_id: str | None = Query(default=None),
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    q = db.query(HartsCopilotPlan).filter(HartsCopilotPlan.organization_id == ctx.organization.id)
    if dataset_id:
        q = q.filter(HartsCopilotPlan.dataset_id == dataset_id)
    rows = q.order_by(HartsCopilotPlan.created_at.desc()).limit(50).all()
    return {"plans": [_serialize_plan(r) for r in rows]}
