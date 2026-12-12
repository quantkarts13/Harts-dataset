"""Harts Dataset API Router: Autonomous Data Engineering, Lakehouse & Warehouse."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.permissions import AuthContext, require_permission
from ..db.session import get_db
from ..models.harts_entities import (
    HartsDataSource,
    HartsDataset,
    HartsDatasetVersion,
    HartsGovernancePolicy,
    HartsIngestionJob,
    HartsLineageEdge,
    HartsMonitoringAlert,
    HartsOrchestratorRun,
    HartsPipeline,
    HartsPipelineRun,
    HartsProfilingReport,
    HartsQualityAssessment,
    HartsQuarantineRecord,
    HartsSecurityFinding,
    HartsWarehouseTable,
)
from ..services.audit_service import record_audit_log
from ..services.harts_agents import AGENT_CATALOG, HartsCentralOrchestrator
from ..services import harts_lakehouse as lh

router = APIRouter(prefix="/harts", tags=["Harts Dataset & Lakehouse"])


# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------

class SourceCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    connector_type: str = Field(..., min_length=1, max_length=64)
    config: dict[str, Any] = Field(default_factory=dict)
    credentials: dict[str, Any] | None = None
    sync_frequency: str = "manual"


class SourceIngestRequest(BaseModel):
    table_name: str = Field(..., min_length=1)
    dataset_name: str | None = None


class QuarantineResolveRequest(BaseModel):
    action: str = Field(..., pattern="^(approve_release|confirm_quarantine|dismiss)$")


class PrivacyScanRequest(BaseModel):
    apply_masking: bool = False


class CleanDatasetRequest(BaseModel):
    operations: list[str] = Field(
        default_factory=lambda: ["trim_whitespace", "deduplicate", "impute_missing", "normalize_dates"]
    )
    target_layer: str = Field(default="silver", pattern="^(bronze|silver|gold)$")


class TransformDatasetRequest(BaseModel):
    steps: list[dict[str, Any]] = Field(default_factory=list)
    target_layer: str = Field(default="gold", pattern="^(silver|gold)$")


class IntegrateDatasetsRequest(BaseModel):
    left_dataset_id: str
    right_dataset_id: str
    join_type: str = Field(default="inner", pattern="^(inner|left|right|outer|union)$")
    join_key: str | None = None
    output_name: str = "integrated_dataset"


class RollbackRequest(BaseModel):
    target_version_id: str


class PipelineCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    pipeline_type: str = Field(default="medallion", pattern="^(etl|elt|medallion)$")
    dag_steps: list[dict[str, Any]] = Field(default_factory=list)
    schedule_cron: str | None = None


class WarehousePublishRequest(BaseModel):
    dataset_id: str
    table_name: str = Field(..., min_length=1, max_length=128)
    model_type: str = Field(default="fact", pattern="^(fact|dimension|mart)$")
    partition_by: str | None = None


class WarehouseQueryRequest(BaseModel):
    sql: str = Field(..., min_length=1)
    limit: int = Field(default=200, ge=1, le=1000)


class GovernancePolicyRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    policy_type: str = Field(..., min_length=1, max_length=64)
    rules: dict[str, Any] = Field(default_factory=dict)


class OrchestrateRequest(BaseModel):
    instruction: str = Field(..., min_length=3)
    dataset_ids: list[str] = Field(default_factory=list)
    auto_approve: bool = False


# ---------------------------------------------------------------------------
# Serializers
# ---------------------------------------------------------------------------

def _serialize_source(s: HartsDataSource) -> dict[str, Any]:
    return {
        "id": s.id,
        "name": s.name,
        "connector_type": s.connector_type,
        "config": s.config_json,
        "has_credentials": bool(s.encrypted_credentials),
        "status": s.status,
        "sync_frequency": s.sync_frequency,
        "schema_metadata": s.schema_metadata_json,
        "last_tested_at": s.last_tested_at.isoformat() if s.last_tested_at else None,
        "created_at": s.created_at.isoformat(),
    }


def _serialize_dataset(d: HartsDataset) -> dict[str, Any]:
    return {
        "id": d.id,
        "source_id": d.source_id,
        "name": d.name,
        "description": d.description,
        "current_layer": d.current_layer,
        "current_version_id": d.current_version_id,
        "row_count": d.row_count,
        "column_count": d.column_count,
        "size_bytes": d.size_bytes,
        "schema": d.schema_json,
        "classification": d.classification,
        "pii_detected": d.pii_detected,
        "quality_score": d.quality_score,
        "retention_days": d.retention_days,
        "legal_hold": d.legal_hold,
        "created_at": d.created_at.isoformat(),
        "updated_at": d.updated_at.isoformat() if d.updated_at else None,
    }


# ---------------------------------------------------------------------------
# Overview, Monitoring & FinOps
# ---------------------------------------------------------------------------

@router.get("/overview")
def get_harts_overview(
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    org_id = ctx.organization.id
    datasets = db.query(HartsDataset).filter(HartsDataset.organization_id == org_id).all()
    sources = db.query(HartsDataSource).filter(HartsDataSource.organization_id == org_id).all()
    pipelines = db.query(HartsPipeline).filter(HartsPipeline.organization_id == org_id).all()
    pipeline_runs = db.query(HartsPipelineRun).filter(HartsPipelineRun.organization_id == org_id).order_by(HartsPipelineRun.started_at.desc()).limit(20).all()
    wh_tables = db.query(HartsWarehouseTable).filter(HartsWarehouseTable.organization_id == org_id).all()
    alerts = db.query(HartsMonitoringAlert).filter(HartsMonitoringAlert.organization_id == org_id).order_by(HartsMonitoringAlert.created_at.desc()).limit(20).all()
    orch_runs = db.query(HartsOrchestratorRun).filter(HartsOrchestratorRun.organization_id == org_id).count()

    total_bytes = sum(d.size_bytes for d in datasets)
    scored = [d.quality_score for d in datasets if d.quality_score is not None]
    avg_quality = round(sum(scored) / len(scored), 2) if scored else None
    layer_counts = {"bronze": 0, "silver": 0, "gold": 0}
    for d in datasets:
        layer_counts[d.current_layer] = layer_counts.get(d.current_layer, 0) + 1

    est_monthly_storage_cost = round((total_bytes / (1024 * 1024 * 1024)) * 0.023, 5)
    est_pipeline_cost = round(sum(r.estimated_cost_usd for r in pipeline_runs), 5)

    return {
        "kpis": {
            "total_sources": len(sources),
            "total_datasets": len(datasets),
            "total_rows": sum(d.row_count for d in datasets),
            "total_bytes": total_bytes,
            "avg_quality_score": avg_quality,
            "warehouse_tables": len(wh_tables),
            "pipelines": len(pipelines),
            "orchestrator_runs": orch_runs,
            "open_alerts": sum(1 for a in alerts if a.status == "open"),
        },
        "medallion_layers": layer_counts,
        "finops": {
            "storage_bytes": total_bytes,
            "estimated_monthly_storage_usd": est_monthly_storage_cost,
            "pipeline_compute_usd": est_pipeline_cost,
        },
        "alerts": [
            {
                "id": a.id,
                "dataset_id": a.dataset_id,
                "alert_type": a.alert_type,
                "severity": a.severity,
                "message": a.message,
                "status": a.status,
                "created_at": a.created_at.isoformat(),
            }
            for a in alerts
        ],
    }


@router.post("/monitoring/alerts/{alert_id}/resolve")
def resolve_alert(
    alert_id: str,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
):
    alert = (
        db.query(HartsMonitoringAlert)
        .filter(HartsMonitoringAlert.id == alert_id, HartsMonitoringAlert.organization_id == ctx.organization.id)
        .first()
    )
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found.")
    alert.status = "resolved"
    db.commit()
    return {"id": alert.id, "status": alert.status}


# ---------------------------------------------------------------------------
# Data Source Management
# ---------------------------------------------------------------------------

@router.get("/connectors")
def list_connectors(_: AuthContext = Depends(require_permission("campaign:read"))):
    return {"connectors": lh.SUPPORTED_CONNECTORS}


@router.get("/sources")
def list_sources(
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(HartsDataSource)
        .filter(HartsDataSource.organization_id == ctx.organization.id)
        .order_by(HartsDataSource.created_at.desc())
        .all()
    )
    return {"sources": [_serialize_source(r) for r in rows]}


@router.post("/sources")
def create_source(
    payload: SourceCreateRequest,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
):
    ctype = payload.connector_type.lower()
    if ctype not in lh.SUPPORTED_CONNECTORS:
        raise HTTPException(status_code=400, detail=f"Unsupported connector_type '{ctype}'.")
    src = HartsDataSource(
        organization_id=ctx.organization.id,
        created_by=ctx.user.id,
        name=payload.name.strip(),
        connector_type=ctype,
        config_json=payload.config,
        encrypted_credentials=lh.encrypt_credentials(payload.credentials),
        sync_frequency=payload.sync_frequency,
        status="configured",
    )
    db.add(src)
    db.flush()
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        action="harts.source.created",
        resource_type="harts_data_source",
        resource_id=src.id,
        details={"connector_type": ctype, "name": src.name},
    )
    db.commit()
    db.refresh(src)
    return _serialize_source(src)


@router.post("/sources/{source_id}/test")
def test_source(
    source_id: str,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
):
    src = (
        db.query(HartsDataSource)
        .filter(HartsDataSource.id == source_id, HartsDataSource.organization_id == ctx.organization.id)
        .first()
    )
    if not src:
        raise HTTPException(status_code=404, detail="Data source not found.")
    result = lh.test_and_discover_source(src)
    src.status = "connected" if result.get("connected") else "error"
    src.schema_metadata_json = result.get("schemas", {})
    src.last_tested_at = datetime.now(timezone.utc)
    db.commit()
    return {"source": _serialize_source(src), "discovery": result}


@router.post("/sources/{source_id}/ingest")
def ingest_source_table(
    source_id: str,
    payload: SourceIngestRequest,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
):
    src = (
        db.query(HartsDataSource)
        .filter(HartsDataSource.id == source_id, HartsDataSource.organization_id == ctx.organization.id)
        .first()
    )
    if not src:
        raise HTTPException(status_code=404, detail="Data source not found.")
    try:
        ds, ver, job = lh.ingest_from_source(
            db,
            source=src,
            org_id=ctx.organization.id,
            user_id=ctx.user.id,
            table_name=payload.table_name,
            dataset_name=payload.dataset_name,
        )
        db.commit()
        return {"dataset": _serialize_dataset(ds), "version_id": ver.id, "job_id": job.id}
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/sources/{source_id}")
def delete_source(
    source_id: str,
    ctx: AuthContext = Depends(require_permission("campaign:delete")),
    db: Session = Depends(get_db),
):
    src = (
        db.query(HartsDataSource)
        .filter(HartsDataSource.id == source_id, HartsDataSource.organization_id == ctx.organization.id)
        .first()
    )
    if not src:
        raise HTTPException(status_code=404, detail="Data source not found.")
    db.delete(src)
    db.commit()
    return {"deleted": True, "id": source_id}


# ---------------------------------------------------------------------------
# Datasets, Ingestion, Preview, Export & Rollback
# ---------------------------------------------------------------------------

@router.get("/datasets")
def list_datasets(
    layer: str | None = Query(default=None),
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    q = db.query(HartsDataset).filter(HartsDataset.organization_id == ctx.organization.id)
    if layer:
        q = q.filter(HartsDataset.current_layer == layer)
    rows = q.order_by(HartsDataset.updated_at.desc()).all()
    return {"datasets": [_serialize_dataset(r) for r in rows]}


@router.post("/datasets/upload")
async def upload_dataset(
    file: UploadFile = File(...),
    name: str | None = Form(default=None),
    description: str | None = Form(default=None),
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
):
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    try:
        df = lh.parse_uploaded_dataframe(file.filename or "upload.csv", content)
        ds, ver, job = lh.ingest_dataframe_to_bronze(
            db,
            org_id=ctx.organization.id,
            user_id=ctx.user.id,
            name=name or (file.filename or "uploaded_dataset").rsplit(".", 1)[0],
            df=df,
            raw_bytes=content,
            raw_filename=file.filename or "upload.csv",
            description=description,
            mode="file_upload",
        )
        record_audit_log(
            db,
            organization_id=ctx.organization.id,
            user_id=ctx.user.id,
            action="harts.dataset.uploaded",
            resource_type="harts_dataset",
            resource_id=ds.id,
            details={"filename": file.filename, "rows": ds.row_count, "checksum": ver.checksum_sha256},
        )
        db.commit()
        return {
            "dataset": _serialize_dataset(ds),
            "version": {
                "id": ver.id,
                "version_number": ver.version_number,
                "layer": ver.layer,
                "checksum_sha256": ver.checksum_sha256,
            },
            "job_id": job.id,
        }
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/datasets/{dataset_id}")
def get_dataset_detail(
    dataset_id: str,
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    ds = (
        db.query(HartsDataset)
        .filter(HartsDataset.id == dataset_id, HartsDataset.organization_id == ctx.organization.id)
        .first()
    )
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    versions = (
        db.query(HartsDatasetVersion)
        .filter(HartsDatasetVersion.dataset_id == ds.id, HartsDatasetVersion.organization_id == ctx.organization.id)
        .order_by(HartsDatasetVersion.version_number.desc())
        .all()
    )
    return {
        "dataset": _serialize_dataset(ds),
        "versions": [
            {
                "id": v.id,
                "version_number": v.version_number,
                "layer": v.layer,
                "checksum_sha256": v.checksum_sha256,
                "row_count": v.row_count,
                "size_bytes": v.size_bytes,
                "operation_summary": v.operation_summary,
                "created_at": v.created_at.isoformat(),
            }
            for v in versions
        ],
    }


@router.get("/datasets/{dataset_id}/preview")
def preview_dataset(
    dataset_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    version_id: str | None = Query(default=None),
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    try:
        ds, ver = lh.get_dataset_and_version(db, ctx.organization.id, dataset_id, version_id)
        df = lh.load_version_df(ver).head(limit)
        records = json.loads(df.to_json(orient="records", date_format="iso"))
        return {
            "dataset_id": ds.id,
            "version_id": ver.id,
            "layer": ver.layer,
            "columns": [str(c) for c in df.columns],
            "rows": records,
            "total_rows": ds.row_count,
        }
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/datasets/{dataset_id}/export")
def export_dataset(
    dataset_id: str,
    fmt: str = Query(default="csv"),
    ctx: AuthContext = Depends(require_permission("report:export")),
    db: Session = Depends(get_db),
):
    try:
        payload, filename, media_type = lh.export_dataset_bytes(
            db, org_id=ctx.organization.id, dataset_id=dataset_id, fmt=fmt
        )
        return Response(
            content=payload,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/datasets/{dataset_id}/rollback")
def rollback_dataset(
    dataset_id: str,
    payload: RollbackRequest,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
):
    try:
        ver = lh.rollback_dataset_version(
            db,
            org_id=ctx.organization.id,
            dataset_id=dataset_id,
            target_version_id=payload.target_version_id,
            user_id=ctx.user.id,
        )
        db.commit()
        return {"restored_version_id": ver.id, "version_number": ver.version_number, "layer": ver.layer}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Profiling, Quality, Security/Quarantine, Privacy
# ---------------------------------------------------------------------------

@router.post("/datasets/{dataset_id}/profile")
def run_profile(
    dataset_id: str,
    ctx: AuthContext = Depends(require_permission("agent:run")),
    db: Session = Depends(get_db),
):
    try:
        rep = lh.profile_dataset(db, org_id=ctx.organization.id, dataset_id=dataset_id)
        db.commit()
        return {"id": rep.id, "summary": rep.summary_json, "created_at": rep.created_at.isoformat()}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/datasets/{dataset_id}/profile")
def get_latest_profile(
    dataset_id: str,
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    rep = (
        db.query(HartsProfilingReport)
        .filter(HartsProfilingReport.dataset_id == dataset_id, HartsProfilingReport.organization_id == ctx.organization.id)
        .order_by(HartsProfilingReport.created_at.desc())
        .first()
    )
    if not rep:
        return {"profile": None}
    return {"profile": {"id": rep.id, "summary": rep.summary_json, "created_at": rep.created_at.isoformat()}}


@router.post("/datasets/{dataset_id}/quality")
def run_quality(
    dataset_id: str,
    ctx: AuthContext = Depends(require_permission("agent:run")),
    db: Session = Depends(get_db),
):
    try:
        qa = lh.assess_data_quality(db, org_id=ctx.organization.id, dataset_id=dataset_id)
        db.commit()
        return {
            "id": qa.id,
            "overall_score": qa.overall_score,
            "dimensions": qa.dimension_scores_json,
            "column_scores": qa.column_scores_json,
            "issues": qa.issues_json,
            "methodology": qa.methodology_note,
            "created_at": qa.created_at.isoformat(),
        }
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/datasets/{dataset_id}/quality")
def get_latest_quality(
    dataset_id: str,
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    qa = (
        db.query(HartsQualityAssessment)
        .filter(HartsQualityAssessment.dataset_id == dataset_id, HartsQualityAssessment.organization_id == ctx.organization.id)
        .order_by(HartsQualityAssessment.created_at.desc())
        .first()
    )
    if not qa:
        return {"quality": None}
    return {
        "quality": {
            "id": qa.id,
            "overall_score": qa.overall_score,
            "dimensions": qa.dimension_scores_json,
            "column_scores": qa.column_scores_json,
            "issues": qa.issues_json,
            "methodology": qa.methodology_note,
            "created_at": qa.created_at.isoformat(),
        }
    }


@router.post("/datasets/{dataset_id}/security-scan")
def run_security_scan(
    dataset_id: str,
    ctx: AuthContext = Depends(require_permission("agent:run")),
    db: Session = Depends(get_db),
):
    try:
        res = lh.run_security_integrity_scan(
            db, org_id=ctx.organization.id, dataset_id=dataset_id, quarantine_anomalies=True
        )
        db.commit()
        return {
            "findings_count": len(res["findings"]),
            "quarantined_count": len(res["quarantined"]),
        }
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/datasets/{dataset_id}/security")
def get_security_status(
    dataset_id: str,
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    findings = (
        db.query(HartsSecurityFinding)
        .filter(HartsSecurityFinding.dataset_id == dataset_id, HartsSecurityFinding.organization_id == ctx.organization.id)
        .order_by(HartsSecurityFinding.created_at.desc())
        .all()
    )
    quarantine = (
        db.query(HartsQuarantineRecord)
        .filter(HartsQuarantineRecord.dataset_id == dataset_id, HartsQuarantineRecord.organization_id == ctx.organization.id)
        .order_by(HartsQuarantineRecord.created_at.desc())
        .all()
    )
    return {
        "findings": [
            {
                "id": f.id,
                "finding_type": f.finding_type,
                "severity": f.severity,
                "confidence": f.confidence,
                "affected_records_count": f.affected_records_count,
                "sample_rows": f.sample_rows_json,
                "detection_reason": f.detection_reason,
                "recommended_action": f.recommended_action,
                "status": f.status,
                "created_at": f.created_at.isoformat(),
            }
            for f in findings
        ],
        "quarantine": [
            {
                "id": q.id,
                "finding_id": q.finding_id,
                "row_indices": q.row_indices_json,
                "sample_rows": q.quarantined_data_json,
                "status": q.status,
                "created_at": q.created_at.isoformat(),
            }
            for q in quarantine
        ],
    }


@router.post("/quarantine/{quarantine_id}/resolve")
def resolve_quarantine(
    quarantine_id: str,
    payload: QuarantineResolveRequest,
    ctx: AuthContext = Depends(require_permission("agent:approve")),
    db: Session = Depends(get_db),
):
    q = (
        db.query(HartsQuarantineRecord)
        .filter(HartsQuarantineRecord.id == quarantine_id, HartsQuarantineRecord.organization_id == ctx.organization.id)
        .first()
    )
    if not q:
        raise HTTPException(status_code=404, detail="Quarantine record not found.")
    q.status = payload.action
    q.reviewed_by = ctx.user.id
    db.commit()
    return {"id": q.id, "status": q.status}


@router.post("/datasets/{dataset_id}/privacy-scan")
def run_privacy_scan(
    dataset_id: str,
    payload: PrivacyScanRequest,
    ctx: AuthContext = Depends(require_permission("agent:run")),
    db: Session = Depends(get_db),
):
    try:
        res = lh.scan_privacy_pii(
            db,
            org_id=ctx.organization.id,
            dataset_id=dataset_id,
            apply_masking=payload.apply_masking,
            user_id=ctx.user.id,
        )
        db.commit()
        return res
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Cleaning, Transformation, Integration
# ---------------------------------------------------------------------------

@router.post("/datasets/{dataset_id}/clean")
def run_clean(
    dataset_id: str,
    payload: CleanDatasetRequest,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
):
    try:
        res = lh.clean_dataset(
            db,
            org_id=ctx.organization.id,
            dataset_id=dataset_id,
            user_id=ctx.user.id,
            operations=payload.operations,
            target_layer=payload.target_layer,
        )
        db.commit()
        return {
            "version_id": res["version"].id,
            "version_number": res["version"].version_number,
            "layer": res["version"].layer,
            "before": res["before"],
            "after": res["after"],
            "applied_operations": res["applied_operations"],
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/datasets/{dataset_id}/transform")
def run_transform(
    dataset_id: str,
    payload: TransformDatasetRequest,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
):
    try:
        ver = lh.transform_dataset(
            db,
            org_id=ctx.organization.id,
            dataset_id=dataset_id,
            user_id=ctx.user.id,
            steps=payload.steps,
            target_layer=payload.target_layer,
        )
        db.commit()
        return {"version_id": ver.id, "version_number": ver.version_number, "layer": ver.layer, "row_count": ver.row_count}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/datasets/integrate")
def run_integrate(
    payload: IntegrateDatasetsRequest,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
):
    try:
        res = lh.integrate_datasets(
            db,
            org_id=ctx.organization.id,
            user_id=ctx.user.id,
            left_dataset_id=payload.left_dataset_id,
            right_dataset_id=payload.right_dataset_id,
            join_type=payload.join_type,
            join_key=payload.join_key,
            output_name=payload.output_name,
        )
        db.commit()
        return {
            "dataset": _serialize_dataset(res["dataset"]),
            "used_join_key": res["used_join_key"],
            "suggested_join_keys": res["suggested_join_keys"],
            "warnings": res["warnings"],
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Pipelines (ETL / ELT / Medallion)
# ---------------------------------------------------------------------------

@router.get("/pipelines")
def list_pipelines(
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    pipes = (
        db.query(HartsPipeline)
        .filter(HartsPipeline.organization_id == ctx.organization.id)
        .order_by(HartsPipeline.created_at.desc())
        .all()
    )
    runs = (
        db.query(HartsPipelineRun)
        .filter(HartsPipelineRun.organization_id == ctx.organization.id)
        .order_by(HartsPipelineRun.started_at.desc())
        .limit(30)
        .all()
    )
    return {
        "pipelines": [
            {
                "id": p.id,
                "name": p.name,
                "pipeline_type": p.pipeline_type,
                "dag_steps": p.dag_steps_json,
                "schedule_cron": p.schedule_cron,
                "version": p.version,
                "status": p.status,
                "created_at": p.created_at.isoformat(),
            }
            for p in pipes
        ],
        "runs": [
            {
                "id": r.id,
                "pipeline_id": r.pipeline_id,
                "status": r.status,
                "duration_ms": r.duration_ms,
                "records_processed": r.records_processed,
                "estimated_cost_usd": r.estimated_cost_usd,
                "step_logs": r.step_logs_json,
                "started_at": r.started_at.isoformat(),
            }
            for r in runs
        ],
    }


@router.post("/pipelines")
def create_pipeline(
    payload: PipelineCreateRequest,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
):
    pipe = HartsPipeline(
        organization_id=ctx.organization.id,
        created_by=ctx.user.id,
        name=payload.name.strip(),
        pipeline_type=payload.pipeline_type,
        dag_steps_json=payload.dag_steps,
        schedule_cron=payload.schedule_cron,
    )
    db.add(pipe)
    db.commit()
    db.refresh(pipe)
    return {"id": pipe.id, "name": pipe.name, "pipeline_type": pipe.pipeline_type, "dag_steps": pipe.dag_steps_json}


@router.post("/pipelines/{pipeline_id}/run")
def execute_pipeline(
    pipeline_id: str,
    dataset_id: str = Query(...),
    ctx: AuthContext = Depends(require_permission("agent:run")),
    db: Session = Depends(get_db),
):
    pipe = (
        db.query(HartsPipeline)
        .filter(HartsPipeline.id == pipeline_id, HartsPipeline.organization_id == ctx.organization.id)
        .first()
    )
    if not pipe:
        raise HTTPException(status_code=404, detail="Pipeline not found.")
    t0 = time.perf_counter()
    step_logs: list[dict[str, Any]] = []
    records_processed = 0
    try:
        ds, _ = lh.get_dataset_and_version(db, ctx.organization.id, dataset_id)
        records_processed = ds.row_count
        for step in pipe.dag_steps_json:
            op = step.get("op", "")
            if op == "profile":
                rep = lh.profile_dataset(db, org_id=ctx.organization.id, dataset_id=dataset_id)
                step_logs.append({"op": "profile", "status": "ok", "report_id": rep.id})
            elif op == "quality":
                qa = lh.assess_data_quality(db, org_id=ctx.organization.id, dataset_id=dataset_id)
                step_logs.append({"op": "quality", "status": "ok", "score": qa.overall_score})
            elif op == "clean":
                res = lh.clean_dataset(
                    db,
                    org_id=ctx.organization.id,
                    dataset_id=dataset_id,
                    user_id=ctx.user.id,
                    operations=step.get("operations", ["trim_whitespace", "deduplicate", "impute_missing"]),
                    target_layer=step.get("target_layer", "silver"),
                )
                records_processed = res["after"]["rows"]
                step_logs.append({"op": "clean", "status": "ok", "after": res["after"]})
            elif op == "security":
                sec = lh.run_security_integrity_scan(db, org_id=ctx.organization.id, dataset_id=dataset_id)
                step_logs.append({"op": "security", "status": "ok", "findings": len(sec["findings"])})
            elif op == "warehouse":
                tbl = lh.publish_to_warehouse(
                    db,
                    org_id=ctx.organization.id,
                    dataset_id=dataset_id,
                    table_name=step.get("table_name", f"fact_{ds.name}"),
                    model_type=step.get("model_type", "fact"),
                )
                step_logs.append({"op": "warehouse", "status": "ok", "table": tbl.table_name})
            else:
                step_logs.append({"op": op, "status": "skipped"})

        dur_ms = round((time.perf_counter() - t0) * 1000, 2)
        run = HartsPipelineRun(
            organization_id=ctx.organization.id,
            pipeline_id=pipe.id,
            status="completed",
            duration_ms=dur_ms,
            records_processed=records_processed,
            estimated_cost_usd=round(dur_ms * 0.000001 + 0.0005, 5),
            step_logs_json=step_logs,
            completed_at=datetime.now(timezone.utc),
        )
        db.add(run)
        db.commit()
        return {"run_id": run.id, "status": run.status, "duration_ms": dur_ms, "step_logs": step_logs}
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Analytical Warehouse & DuckDB SQL Workspace
# ---------------------------------------------------------------------------

@router.get("/warehouse/tables")
def list_warehouse_tables(
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(HartsWarehouseTable)
        .filter(HartsWarehouseTable.organization_id == ctx.organization.id)
        .order_by(HartsWarehouseTable.created_at.desc())
        .all()
    )
    return {
        "tables": [
            {
                "id": t.id,
                "dataset_id": t.dataset_id,
                "table_name": t.table_name,
                "model_type": t.model_type,
                "schema": t.schema_json,
                "partition_by": t.partition_by,
                "row_count": t.row_count,
                "sql_ddl": t.sql_ddl,
                "created_at": t.created_at.isoformat(),
            }
            for t in rows
        ]
    }


@router.post("/warehouse/publish")
def publish_warehouse_table(
    payload: WarehousePublishRequest,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
):
    try:
        tbl = lh.publish_to_warehouse(
            db,
            org_id=ctx.organization.id,
            dataset_id=payload.dataset_id,
            table_name=payload.table_name,
            model_type=payload.model_type,
            partition_by=payload.partition_by,
        )
        db.commit()
        return {"id": tbl.id, "table_name": tbl.table_name, "row_count": tbl.row_count, "sql_ddl": tbl.sql_ddl}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/warehouse/query")
def query_warehouse(
    payload: WarehouseQueryRequest,
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    try:
        return lh.execute_warehouse_sql(
            db, org_id=ctx.organization.id, sql=payload.sql, limit=payload.limit
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Lineage & Governance
# ---------------------------------------------------------------------------

@router.get("/lineage")
def list_lineage(
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    edges = (
        db.query(HartsLineageEdge)
        .filter(HartsLineageEdge.organization_id == ctx.organization.id)
        .order_by(HartsLineageEdge.created_at.desc())
        .limit(100)
        .all()
    )
    return {
        "edges": [
            {
                "id": e.id,
                "source_dataset_id": e.source_dataset_id,
                "target_dataset_id": e.target_dataset_id,
                "operation": e.operation,
                "details": e.details_json,
                "created_at": e.created_at.isoformat(),
            }
            for e in edges
        ]
    }


@router.get("/governance/policies")
def list_policies(
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(HartsGovernancePolicy)
        .filter(HartsGovernancePolicy.organization_id == ctx.organization.id)
        .order_by(HartsGovernancePolicy.created_at.desc())
        .all()
    )
    return {
        "policies": [
            {
                "id": p.id,
                "name": p.name,
                "policy_type": p.policy_type,
                "rules": p.rules_json,
                "status": p.status,
                "created_at": p.created_at.isoformat(),
            }
            for p in rows
        ]
    }


@router.post("/governance/policies")
def create_policy(
    payload: GovernancePolicyRequest,
    ctx: AuthContext = Depends(require_permission("org:write")),
    db: Session = Depends(get_db),
):
    pol = HartsGovernancePolicy(
        organization_id=ctx.organization.id,
        name=payload.name.strip(),
        policy_type=payload.policy_type,
        rules_json=payload.rules,
    )
    db.add(pol)
    db.commit()
    db.refresh(pol)
    return {"id": pol.id, "name": pol.name, "policy_type": pol.policy_type, "status": pol.status}


# ---------------------------------------------------------------------------
# 21-Agent Central Orchestrator
# ---------------------------------------------------------------------------

@router.get("/agents/catalog")
def get_agent_catalog(_: AuthContext = Depends(require_permission("campaign:read"))):
    return {"agents": AGENT_CATALOG, "total_agents": len(AGENT_CATALOG)}


@router.post("/orchestrate")
def start_orchestration(
    payload: OrchestrateRequest,
    ctx: AuthContext = Depends(require_permission("agent:run")),
    db: Session = Depends(get_db),
):
    try:
        orch = HartsCentralOrchestrator(db, org_id=ctx.organization.id, user_id=ctx.user.id)
        run = orch.run(
            instruction=payload.instruction,
            dataset_ids=payload.dataset_ids,
            auto_approve=payload.auto_approve,
        )
        db.commit()
        return {
            "id": run.id,
            "status": run.status,
            "instruction": run.user_instruction,
            "execution_plan": run.execution_plan_json,
            "agent_assignments": run.agent_assignments_json,
            "agent_logs": run.agent_logs_json,
            "final_report": run.final_report_json,
            "governance_eval": run.governance_eval_json,
            "created_at": run.created_at.isoformat(),
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/orchestrate/runs")
def list_orchestration_runs(
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    runs = (
        db.query(HartsOrchestratorRun)
        .filter(HartsOrchestratorRun.organization_id == ctx.organization.id)
        .order_by(HartsOrchestratorRun.created_at.desc())
        .limit(30)
        .all()
    )
    return {
        "runs": [
            {
                "id": r.id,
                "status": r.status,
                "instruction": r.user_instruction,
                "execution_plan": r.execution_plan_json,
                "agent_assignments": r.agent_assignments_json,
                "agent_logs": r.agent_logs_json,
                "final_report": r.final_report_json,
                "governance_eval": r.governance_eval_json,
                "created_at": r.created_at.isoformat(),
                "completed_at": r.completed_at.isoformat() if r.completed_at else None,
            }
            for r in runs
        ]
    }


@router.post("/orchestrate/runs/{run_id}/approve")
def approve_orchestration_run(
    run_id: str,
    ctx: AuthContext = Depends(require_permission("agent:approve")),
    db: Session = Depends(get_db),
):
    try:
        orch = HartsCentralOrchestrator(db, org_id=ctx.organization.id, user_id=ctx.user.id)
        run = orch.approve_and_execute(run_id)
        db.commit()
        return {
            "id": run.id,
            "status": run.status,
            "agent_logs": run.agent_logs_json,
            "final_report": run.final_report_json,
            "governance_eval": run.governance_eval_json,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

