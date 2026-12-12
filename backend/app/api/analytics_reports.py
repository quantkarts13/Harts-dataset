"""Organization-scoped Analytics and downloadable CSV / PDF Reports."""

from __future__ import annotations

import csv
import io
import sys
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from sqlalchemy.orm import Session

from ..core.cache import cache
from ..core.config import COMPETITION_CODE_DIR
from ..core.permissions import AuthContext, require_permission
from ..db.session import get_db
from ..models.entities import (
    ABExperiment,
    AgentTask,
    ApprovalRequest,
    AuditLog,
    Campaign,
    CreativeAsset,
    EvidenceRecord,
)


router = APIRouter(tags=["Analytics & Reports"])


@router.get("/analytics/dashboard")
def get_org_dashboard(
    ctx: AuthContext = Depends(require_permission("org:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    org_id = ctx.organization.id
    cache_key = f"org_dashboard:{org_id}"
    cached = cache.get_json(cache_key)
    if cached is not None:
        return cached
    campaigns = db.query(Campaign).filter(Campaign.organization_id == org_id).all()
    tasks = (
        db.query(AgentTask)
        .filter(AgentTask.organization_id == org_id)
        .order_by(AgentTask.created_at.desc())
        .all()
    )
    approvals_pending = (
        db.query(ApprovalRequest)
        .filter(ApprovalRequest.organization_id == org_id, ApprovalRequest.status == "pending")
        .count()
    )
    evidence_count = db.query(EvidenceRecord).filter(EvidenceRecord.organization_id == org_id).count()
    verified_evidence = (
        db.query(EvidenceRecord)
        .filter(EvidenceRecord.organization_id == org_id, EvidenceRecord.verified.is_(True))
        .count()
    )
    creatives_count = db.query(CreativeAsset).filter(CreativeAsset.organization_id == org_id).count()
    experiments_count = db.query(ABExperiment).filter(ABExperiment.organization_id == org_id).count()
    recent_logs = (
        db.query(AuditLog)
        .filter(AuditLog.organization_id == org_id)
        .order_by(AuditLog.created_at.desc())
        .limit(8)
        .all()
    )

    active_campaigns = [c for c in campaigns if c.status == "active"]
    total_budget = round(sum(c.budget_usd for c in active_campaigns), 2)
    allocated_budget = round(sum(c.allocated_budget_usd for c in active_campaigns), 2)
    completed_tasks = [t for t in tasks if t.status in {"completed", "awaiting_approval"}]

    payload = {
        "kpis": {
            "total_campaigns": len(campaigns),
            "active_campaigns": len(active_campaigns),
            "completed_analyses": len(completed_tasks),
            "total_tasks": len(tasks),
            "budget_total_usd": total_budget,
            "budget_allocated_usd": allocated_budget,
            "budget_remaining_usd": round(max(0.0, total_budget - allocated_budget), 2),
            "pending_approvals": approvals_pending,
            "evidence_count": evidence_count,
            "verified_evidence_count": verified_evidence,
            "creatives_count": creatives_count,
            "experiments_count": experiments_count,
        },
        "campaign_budget_chart": [
            {
                "name": c.name[:24],
                "budget_usd": c.budget_usd,
                "allocated_usd": c.allocated_budget_usd,
            }
            for c in active_campaigns[:8]
        ],
        "latest_recommendations": [
            {
                "task_id": t.id,
                "campaign_id": t.campaign_id,
                "task_type": t.task_type,
                "status": t.status,
                "summary": (t.result_json or {}).get("concise_summary") or t.interpreted_objective,
                "created_at": t.created_at.isoformat(),
            }
            for t in tasks[:5]
        ],
        "recent_activities": [
            {
                "id": l.id,
                "action": l.action,
                "resource_type": l.resource_type,
                "created_at": l.created_at.isoformat(),
            }
            for l in recent_logs
        ],
    }
    cache.set_json(cache_key, payload, ttl_seconds=45)
    return payload


@router.get("/analytics/overview")
def get_analytics_overview(
    start_date: str = Query(default=""),
    end_date: str = Query(default=""),
    campaign_id: str = Query(default=""),
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    org_id = ctx.organization.id
    q = db.query(Campaign).filter(Campaign.organization_id == org_id)
    if campaign_id:
        q = q.filter(Campaign.id == campaign_id)
    campaigns = q.all()

    tasks_q = db.query(AgentTask).filter(AgentTask.organization_id == org_id)
    if campaign_id:
        tasks_q = tasks_q.filter(AgentTask.campaign_id == campaign_id)
    tasks = tasks_q.all()

    if str(COMPETITION_CODE_DIR) not in sys.path:
        sys.path.insert(0, str(COMPETITION_CODE_DIR))
    from api.services.campaign_service import get_performance_analytics

    archive_perf = get_performance_analytics()
    monthly = archive_perf.get("by_month", [])
    if start_date:
        monthly = [m for m in monthly if m["month"] >= start_date[:7]]
    if end_date:
        monthly = [m for m in monthly if m["month"] <= end_date[:7]]

    return {
        "organization_summary": {
            "campaigns_count": len(campaigns),
            "total_budget_usd": round(sum(c.budget_usd for c in campaigns), 2),
            "total_allocated_usd": round(sum(c.allocated_budget_usd for c in campaigns), 2),
            "utilization_pct": round(
                (100.0 * sum(c.allocated_budget_usd for c in campaigns) / sum(c.budget_usd for c in campaigns))
                if sum(c.budget_usd for c in campaigns) > 0
                else 0.0,
                2,
            ),
            "agent_tasks_count": len(tasks),
            "completed_tasks_count": sum(1 for t in tasks if t.status == "completed"),
        },
        "archive_performance": {
            "totals": archive_perf.get("totals", {}),
            "by_month": monthly,
            "by_platform": archive_perf.get("by_platform", []),
        },
    }


@router.get("/reports/export.csv")
def export_csv_report(
    ctx: AuthContext = Depends(require_permission("report:export")),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    campaigns = (
        db.query(Campaign)
        .filter(Campaign.organization_id == ctx.organization.id)
        .order_by(Campaign.created_at.desc())
        .all()
    )
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([
        "campaign_id",
        "name",
        "status",
        "objective",
        "success_event",
        "budget_usd",
        "allocated_budget_usd",
        "remaining_budget_usd",
        "as_of",
        "created_at",
    ])
    for c in campaigns:
        writer.writerow([
            c.id,
            c.name,
            c.status,
            c.objective,
            c.success_event,
            f"{c.budget_usd:.2f}",
            f"{c.allocated_budget_usd:.2f}",
            f"{max(0.0, c.budget_usd - c.allocated_budget_usd):.2f}",
            c.as_of,
            c.created_at.isoformat(),
        ])

    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{ctx.organization.slug}-campaigns-report.csv"'},
    )


@router.get("/reports/export.pdf")
def export_pdf_report(
    ctx: AuthContext = Depends(require_permission("report:export")),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    campaigns = (
        db.query(Campaign)
        .filter(Campaign.organization_id == ctx.organization.id)
        .order_by(Campaign.created_at.desc())
        .all()
    )
    tasks = (
        db.query(AgentTask)
        .filter(AgentTask.organization_id == ctx.organization.id)
        .order_by(AgentTask.created_at.desc())
        .limit(10)
        .all()
    )

    pdf_buf = io.BytesIO()
    c = canvas.Canvas(pdf_buf, pagesize=letter)
    width, height = letter
    y = height - 50

    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, y, f"H&R Agent Orchestrator - Executive Report")
    y -= 22
    c.setFont("Helvetica", 11)
    c.drawString(50, y, f"Organization: {ctx.organization.name} ({ctx.organization.industry or 'Marketing'})")
    y -= 16
    c.drawString(50, y, f"Generated by: {ctx.user.full_name} ({ctx.user.email})")
    y -= 28

    c.setFont("Helvetica-Bold", 13)
    c.drawString(50, y, f"Campaign Portfolio ({len(campaigns)} Campaigns)")
    y -= 18
    c.setFont("Helvetica", 10)
    for camp in campaigns[:15]:
        line = (
            f"- {camp.name[:42]} | {camp.status.upper()} | Obj: {camp.objective} | "
            f"Budget: ${camp.budget_usd:.2f} | Allocated: ${camp.allocated_budget_usd:.2f}"
        )
        c.drawString(55, y, line)
        y -= 15
        if y < 90:
            c.showPage()
            y = height - 50

    y -= 12
    c.setFont("Helvetica-Bold", 13)
    c.drawString(50, y, f"Recent AI Agent Executions ({len(tasks)})")
    y -= 18
    c.setFont("Helvetica", 10)
    for t in tasks[:10]:
        summary = (t.result_json or {}).get("concise_summary") or t.interpreted_objective or t.user_request
        c.drawString(55, y, f"- [{t.status}] {t.task_type}: {str(summary)[:75]}")
        y -= 15
        if y < 60:
            c.showPage()
            y = height - 50

    c.save()
    pdf_buf.seek(0)
    return StreamingResponse(
        pdf_buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{ctx.organization.slug}-executive-report.pdf"'},
    )

