"""Evidence Explorer: browse, filter, verify, and ingest CSV/Excel campaign evidence."""

from __future__ import annotations

import io
import uuid
from typing import Any

import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.permissions import AuthContext, require_permission
from ..db.session import get_db
from ..models.entities import Campaign, EvidenceRecord
from ..services.audit_service import record_audit_log


router = APIRouter(prefix="/evidence", tags=["Evidence Explorer"])


class EvidenceCreateRequest(BaseModel):
    campaign_id: str | None = None
    source_type: str = Field(default="manual_note", max_length=64)
    source_ref_id: str = Field(default_factory=lambda: f"ev_{uuid.uuid4().hex[:8]}")
    title: str = Field(min_length=2, max_length=255)
    summary: str = Field(min_length=2)
    metrics: dict[str, Any] = Field(default_factory=dict)
    effective_date: str | None = None
    verified: bool = True


@router.get("")
def list_evidence(
    campaign_id: str | None = Query(default=None),
    source_type: str | None = Query(default=None),
    search: str = Query(default=""),
    limit: int = Query(default=100, ge=1, le=300),
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    q = db.query(EvidenceRecord).filter(EvidenceRecord.organization_id == ctx.organization.id)
    if campaign_id:
        q = q.filter(EvidenceRecord.campaign_id == campaign_id)
    if source_type:
        q = q.filter(EvidenceRecord.source_type == source_type)
    if search.strip():
        like = f"%{search.strip()}%"
        q = q.filter(
            EvidenceRecord.title.ilike(like)
            | EvidenceRecord.summary.ilike(like)
            | EvidenceRecord.source_ref_id.ilike(like)
        )
    rows = q.order_by(EvidenceRecord.created_at.desc()).limit(limit).all()
    return {
        "total": len(rows),
        "evidence": [
            {
                "id": r.id,
                "campaign_id": r.campaign_id,
                "source_type": r.source_type,
                "source_ref_id": r.source_ref_id,
                "title": r.title,
                "summary": r.summary,
                "metrics": r.metrics_json,
                "effective_date": r.effective_date,
                "verified": r.verified,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_evidence(
    payload: EvidenceCreateRequest,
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

    rec = EvidenceRecord(
        organization_id=ctx.organization.id,
        campaign_id=payload.campaign_id,
        source_type=payload.source_type,
        source_ref_id=payload.source_ref_id,
        title=payload.title,
        summary=payload.summary,
        metrics_json=payload.metrics,
        effective_date=payload.effective_date,
        verified=payload.verified,
    )
    db.add(rec)
    db.flush()
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        action="evidence.created",
        resource_type="evidence_record",
        resource_id=rec.id,
    )
    db.commit()
    return {"id": rec.id, "source_ref_id": rec.source_ref_id, "title": rec.title}


@router.post("/upload-csv", status_code=status.HTTP_201_CREATED)
async def upload_tabular_evidence(
    file: UploadFile = File(...),
    campaign_id: str | None = Form(default=None),
    ctx: AuthContext = Depends(require_permission("creative:upload")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if campaign_id:
        camp = (
            db.query(Campaign)
            .filter(Campaign.id == campaign_id, Campaign.organization_id == ctx.organization.id)
            .first()
        )
        if not camp:
            raise HTTPException(status_code=404, detail="Campaign not found in your organization.")

    filename = file.filename or "upload.csv"
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext not in {"csv", "xlsx", "xls"}:
        raise HTTPException(status_code=400, detail="Only .csv, .xlsx, or .xls files are supported.")

    raw = await file.read()
    try:
        df = pd.read_csv(io.BytesIO(raw)) if ext == "csv" else pd.read_excel(io.BytesIO(raw))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not parse spreadsheet: {exc}") from exc

    if df.empty:
        raise HTTPException(status_code=400, detail="Uploaded spreadsheet contains zero rows.")

    numeric_cols = df.select_dtypes(include="number").columns.tolist()
    summary_stats = {
        col: {
            "sum": round(float(df[col].sum()), 2),
            "mean": round(float(df[col].mean()), 2),
        }
        for col in numeric_cols[:8]
    }
    preview_rows = df.head(5).fillna("").to_dict(orient="records")

    rec = EvidenceRecord(
        organization_id=ctx.organization.id,
        campaign_id=campaign_id or None,
        source_type="csv_upload",
        source_ref_id=f"sheet_{uuid.uuid4().hex[:8]}",
        title=f"Uploaded Dataset: {filename}",
        summary=f"Ingested {len(df)} rows across {len(df.columns)} columns ({', '.join(map(str, df.columns[:6]))}).",
        metrics_json={
            "row_count": int(len(df)),
            "columns": [str(c) for c in df.columns],
            "numeric_totals": summary_stats,
            "preview": preview_rows,
        },
        verified=True,
    )
    db.add(rec)
    db.flush()
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        action="evidence.spreadsheet_uploaded",
        resource_type="evidence_record",
        resource_id=rec.id,
        details={"filename": filename, "rows": int(len(df))},
    )
    db.commit()

    return {
        "id": rec.id,
        "source_ref_id": rec.source_ref_id,
        "row_count": int(len(df)),
        "columns": [str(c) for c in df.columns],
        "numeric_totals": summary_stats,
        "preview": preview_rows,
    }

