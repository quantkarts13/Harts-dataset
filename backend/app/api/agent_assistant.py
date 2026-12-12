"""H&R AI Assistant conversational workspace, structured tasks, SSE stream, and approvals."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.cache import cache
from ..core.permissions import AuthContext, require_permission
from ..db.session import get_db
from ..models.entities import (
    AgentTask,
    ApprovalRequest,
    Campaign,
    ChatMessage,
    Conversation,
)
from ..services.assistant_service import detect_intent_and_gaps, execute_agent_task
from ..services.audit_service import record_audit_log
from ..services.billing_service import check_and_increment_agent_quota


router = APIRouter(prefix="/agent", tags=["H&R AI Assistant & Agent Tasks"])


class ChatSendRequest(BaseModel):
    conversation_id: str | None = None
    campaign_id: str | None = None
    message: str = Field(min_length=1)
    attachments: list[dict[str, Any]] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
    confirm_execution: bool = False


class StructuredTaskRequest(BaseModel):
    task_type: Literal["budget_optimization", "campaign_analysis", "creative_analysis", "campaign_strategy"]
    campaign_id: str | None = None
    objective: str = "cost_per_outcome"
    budget_usd: float | None = Field(default=None, ge=0.0)
    as_of: str = "2026-12-31"
    question: str = ""
    parameters: dict[str, Any] = Field(default_factory=dict)


class ApprovalDecisionRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    review_note: str = ""


@router.get("/conversations")
def list_conversations(
    search: str = Query(default=""),
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    q = db.query(Conversation).filter(
        Conversation.organization_id == ctx.organization.id,
        Conversation.user_id == ctx.user.id,
    )
    if search.strip():
        q = q.filter(Conversation.title.ilike(f"%{search.strip()}%"))
    convs = q.order_by(Conversation.updated_at.desc()).limit(50).all()
    return {
        "conversations": [
            {
                "id": c.id,
                "campaign_id": c.campaign_id,
                "title": c.title,
                "created_at": c.created_at.isoformat(),
                "updated_at": c.updated_at.isoformat(),
            }
            for c in convs
        ]
    }


@router.get("/conversations/{conversation_id}")
def get_conversation(
    conversation_id: str,
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    conv = (
        db.query(Conversation)
        .filter(
            Conversation.id == conversation_id,
            Conversation.organization_id == ctx.organization.id,
            Conversation.user_id == ctx.user.id,
        )
        .first()
    )
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    msgs = (
        db.query(ChatMessage)
        .filter(ChatMessage.conversation_id == conv.id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    )
    return {
        "conversation": {
            "id": conv.id,
            "title": conv.title,
            "campaign_id": conv.campaign_id,
            "context": conv.context_json,
        },
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "attachments": m.attachments_json,
                "clarification_questions": m.clarification_questions_json,
                "task_id": m.task_id,
                "created_at": m.created_at.isoformat(),
            }
            for m in msgs
        ],
    }


@router.post("/assistant/chat")
def assistant_chat(
    payload: ChatSendRequest,
    ctx: AuthContext = Depends(require_permission("agent:run")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    org_campaigns = (
        db.query(Campaign)
        .filter(Campaign.organization_id == ctx.organization.id, Campaign.status != "archived")
        .all()
    )

    conv: Conversation | None = None
    if payload.conversation_id:
        conv = (
            db.query(Conversation)
            .filter(
                Conversation.id == payload.conversation_id,
                Conversation.organization_id == ctx.organization.id,
                Conversation.user_id == ctx.user.id,
            )
            .first()
        )
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found.")
    else:
        conv = Conversation(
            organization_id=ctx.organization.id,
            user_id=ctx.user.id,
            campaign_id=payload.campaign_id,
            title=payload.message.strip()[:80],
            context_json={},
        )
        db.add(conv)
        db.flush()

    target_campaign_id = payload.campaign_id or conv.campaign_id
    campaign = (
        db.query(Campaign)
        .filter(Campaign.id == target_campaign_id, Campaign.organization_id == ctx.organization.id)
        .first()
        if target_campaign_id
        else None
    )

    user_msg = ChatMessage(
        conversation_id=conv.id,
        role="user",
        content=payload.message,
        attachments_json=payload.attachments,
    )
    db.add(user_msg)

    analysis = detect_intent_and_gaps(
        message=payload.message,
        campaign=campaign,
        org=ctx.organization,
        org_campaigns=org_campaigns,
        explicit_params=payload.parameters,
    )
    resolved_campaign = analysis["resolved_campaign"]
    if resolved_campaign:
        conv.campaign_id = resolved_campaign.id

    if analysis["needs_clarification"] and not payload.confirm_execution:
        q_lines = "\n".join(f"- {q['question']}" for q in analysis["clarification_questions"])
        reply = (
            f"I understood your goal (**{analysis['interpreted_objective']}**). "
            f"Before executing the decision engine, please clarify:\n{q_lines}"
        )
        assistant_msg = ChatMessage(
            conversation_id=conv.id,
            role="assistant",
            content=reply,
            clarification_questions_json=analysis["clarification_questions"],
        )
        db.add(assistant_msg)
        db.commit()
        return {
            "conversation_id": conv.id,
            "status": "awaiting_clarification",
            "assistant_message": reply,
            "clarification_questions": analysis["clarification_questions"],
            "task": None,
        }

    check_and_increment_agent_quota(db, ctx.organization.id)
    task = AgentTask(
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        campaign_id=resolved_campaign.id if resolved_campaign else None,
        conversation_id=conv.id,
        task_type=analysis["task_type"],
        user_request=payload.message,
        interpreted_objective=analysis["interpreted_objective"],
        parameters_json={
            **payload.parameters,
            "budget_usd": analysis["budget_usd"],
            "objective": analysis["objective"],
        },
        status="queued",
    )
    db.add(task)
    db.flush()

    result = execute_agent_task(db, task=task, campaign=resolved_campaign, org=ctx.organization)
    reply_text = result.get("concise_summary") or result.get("rationale") or "Task completed."
    assistant_msg = ChatMessage(
        conversation_id=conv.id,
        role="assistant",
        content=reply_text,
        task_id=task.id,
    )
    db.add(assistant_msg)
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        action="agent.task_executed",
        resource_type="agent_task",
        resource_id=task.id,
        details={"task_type": task.task_type, "status": task.status},
    )
    db.commit()
    cache.set_task_state(task.id, {"status": task.status, "tools": task.tools_selected_json})
    cache.delete(f"org_dashboard:{ctx.organization.id}")

    return {
        "conversation_id": conv.id,
        "status": task.status,
        "assistant_message": reply_text,
        "clarification_questions": [],
        "task": _serialize_task(task),
    }


@router.post("/tasks", status_code=status.HTTP_201_CREATED)
def run_structured_task(
    payload: StructuredTaskRequest,
    ctx: AuthContext = Depends(require_permission("agent:run")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    campaign = None
    if payload.campaign_id:
        campaign = (
            db.query(Campaign)
            .filter(Campaign.id == payload.campaign_id, Campaign.organization_id == ctx.organization.id)
            .first()
        )
        if not campaign:
            raise HTTPException(status_code=404, detail="Campaign not found in your organization.")

    check_and_increment_agent_quota(db, ctx.organization.id)
    task = AgentTask(
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        campaign_id=campaign.id if campaign else None,
        task_type=payload.task_type,
        user_request=payload.question or f"Structured {payload.task_type} execution",
        interpreted_objective=f"{payload.task_type} ({payload.objective})",
        parameters_json={
            **payload.parameters,
            "budget_usd": payload.budget_usd if payload.budget_usd is not None else (campaign.budget_usd if campaign else 0.0),
            "objective": payload.objective,
            "as_of": payload.as_of,
        },
        status="queued",
    )
    db.add(task)
    db.flush()
    execute_agent_task(db, task=task, campaign=campaign, org=ctx.organization)
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        action="agent.structured_task_executed",
        resource_type="agent_task",
        resource_id=task.id,
    )
    db.commit()
    return _serialize_task(task)


def _serialize_task(t: AgentTask) -> dict[str, Any]:
    return {
        "id": t.id,
        "campaign_id": t.campaign_id,
        "conversation_id": t.conversation_id,
        "task_type": t.task_type,
        "user_request": t.user_request,
        "interpreted_objective": t.interpreted_objective,
        "parameters": t.parameters_json,
        "status": t.status,
        "operating_mode": t.operating_mode,
        "model_used": t.model_used,
        "tools_selected": t.tools_selected_json,
        "execution_logs": t.execution_logs_json,
        "evidence_refs": t.evidence_refs_json,
        "result": t.result_json,
        "error": t.error,
        "created_at": t.created_at.isoformat(),
        "completed_at": t.completed_at.isoformat() if t.completed_at else None,
    }


@router.get("/tasks")
def list_tasks(
    status_filter: str = Query(default="", alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    q = db.query(AgentTask).filter(AgentTask.organization_id == ctx.organization.id)
    if status_filter:
        q = q.filter(AgentTask.status == status_filter)
    rows = q.order_by(AgentTask.created_at.desc()).limit(limit).all()
    return {"tasks": [_serialize_task(t) for t in rows]}


@router.get("/tasks/{task_id}")
def get_task(
    task_id: str,
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    task = (
        db.query(AgentTask)
        .filter(AgentTask.id == task_id, AgentTask.organization_id == ctx.organization.id)
        .first()
    )
    if not task:
        raise HTTPException(status_code=404, detail="Agent task not found.")
    return _serialize_task(task)


@router.get("/tasks/{task_id}/stream")
async def stream_task_events(
    task_id: str,
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Server-Sent Events endpoint emitting actual recorded backend execution steps."""
    task = (
        db.query(AgentTask)
        .filter(AgentTask.id == task_id, AgentTask.organization_id == ctx.organization.id)
        .first()
    )
    if not task:
        raise HTTPException(status_code=404, detail="Agent task not found.")

    async def event_gen():
        for log_entry in task.execution_logs_json or []:
            yield f"data: {json.dumps(log_entry)}\n\n"
            await asyncio.sleep(0.05)
        yield f"event: complete\ndata: {json.dumps({'status': task.status, 'task_id': task.id})}\n\n"

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@router.post("/tasks/{task_id}/cancel")
def cancel_task(
    task_id: str,
    ctx: AuthContext = Depends(require_permission("agent:run")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    task = (
        db.query(AgentTask)
        .filter(AgentTask.id == task_id, AgentTask.organization_id == ctx.organization.id)
        .first()
    )
    if not task:
        raise HTTPException(status_code=404, detail="Agent task not found.")
    if task.status in {"completed", "cancelled"}:
        raise HTTPException(status_code=400, detail=f"Cannot cancel task in '{task.status}' state.")
    task.status = "cancelled"
    db.commit()
    return _serialize_task(task)


@router.post("/tasks/{task_id}/retry")
def retry_task(
    task_id: str,
    ctx: AuthContext = Depends(require_permission("agent:run")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    task = (
        db.query(AgentTask)
        .filter(AgentTask.id == task_id, AgentTask.organization_id == ctx.organization.id)
        .first()
    )
    if not task:
        raise HTTPException(status_code=404, detail="Agent task not found.")
    if task.status not in {"failed", "cancelled"}:
        raise HTTPException(status_code=400, detail="Only failed or cancelled tasks can be retried.")
    campaign = (
        db.query(Campaign).filter(Campaign.id == task.campaign_id, Campaign.organization_id == ctx.organization.id).first()
        if task.campaign_id
        else None
    )
    check_and_increment_agent_quota(db, ctx.organization.id)
    execute_agent_task(db, task=task, campaign=campaign, org=ctx.organization)
    db.commit()
    return _serialize_task(task)


@router.get("/approvals")
def list_approvals(
    status_filter: str = Query(default="", alias="status"),
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    q = db.query(ApprovalRequest).filter(ApprovalRequest.organization_id == ctx.organization.id)
    if status_filter:
        q = q.filter(ApprovalRequest.status == status_filter)
    rows = q.order_by(ApprovalRequest.created_at.desc()).limit(100).all()
    return {
        "approvals": [
            {
                "id": a.id,
                "task_id": a.task_id,
                "campaign_id": a.campaign_id,
                "action_type": a.action_type,
                "title": a.title,
                "proposed_changes": a.proposed_changes_json,
                "budget_impact_usd": a.budget_impact_usd,
                "warnings": a.warnings_json,
                "supporting_evidence": a.supporting_evidence_json,
                "status": a.status,
                "review_note": a.review_note,
                "created_at": a.created_at.isoformat(),
                "reviewed_at": a.reviewed_at.isoformat() if a.reviewed_at else None,
            }
            for a in rows
        ]
    }


@router.post("/approvals/{approval_id}/decision")
def decide_approval(
    approval_id: str,
    payload: ApprovalDecisionRequest,
    ctx: AuthContext = Depends(require_permission("agent:approve")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    approval = (
        db.query(ApprovalRequest)
        .filter(ApprovalRequest.id == approval_id, ApprovalRequest.organization_id == ctx.organization.id)
        .first()
    )
    if not approval:
        raise HTTPException(status_code=404, detail="Approval request not found.")
    if approval.status != "pending":
        raise HTTPException(status_code=400, detail=f"Approval already '{approval.status}'.")

    approval.status = payload.decision
    approval.reviewed_by = ctx.user.id
    approval.review_note = payload.review_note
    approval.reviewed_at = datetime.now(timezone.utc)

    task = db.query(AgentTask).filter(AgentTask.id == approval.task_id).first()
    if task:
        task.status = "completed"

    if payload.decision == "approved" and approval.campaign_id:
        camp = db.query(Campaign).filter(Campaign.id == approval.campaign_id).first()
        if camp:
            camp.allocated_budget_usd = min(camp.budget_usd, round(approval.budget_impact_usd, 2))

    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        action=f"approval.{payload.decision}",
        resource_type="approval_request",
        resource_id=approval.id,
        details={"budget_impact_usd": approval.budget_impact_usd, "note": payload.review_note},
    )
    db.commit()
    cache.delete(f"org_dashboard:{ctx.organization.id}")
    return {"id": approval.id, "status": approval.status}

