"""Companion API Router for Harts Dataset Platform Engines.

Exposes tenant-isolated endpoints under /api/v1/harts/* for:
- Runtime & adapter capability discovery (ELT Funnel contract, Spark/Delta/Iceberg/Celery/RabbitMQ/MLflow status)
- Business Data Contracts (versioned rules + metric variation thresholds)
- Change Intelligence Engine (canonical SHA-256 fingerprints, I/U/D diff, schema drift, watermarks)
- Transaction, Merge & Rejection Engine (staging, row-level provenance, merge commit, rollback)
- Deterministic DAG Execution Engine (validation, cycle detection, retries, checkpoints, cancel/resume)
- AI Recommendations & Immutable Plan-Bound Approval Center (LOW/MEDIUM/HIGH + stale invalidation)
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.permissions import AuthContext, require_permission
from ..db.session import get_db
from ..models.harts_entities import (
    HartsApprovalRequest,
    HartsChangeManifest,
    HartsDataContract,
    HartsDagExecution,
    HartsExecutionCommit,
    HartsRejectedRecord,
    HartsStagingBatch,
)
from ..services import harts_adapters as adapters
from ..services import harts_ai_governance as ai_gov
from ..services import harts_change_intelligence as ci
from ..services import harts_contracts as contracts
from ..services import harts_execution as dag_exec
from ..services import harts_transaction as tx
from ..services.audit_service import record_audit_log

router = APIRouter(prefix="/harts", tags=["Harts Platform Engines"])


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------

class ContractCreateRequest(BaseModel):
    dataset_id: str
    name: str = Field(..., min_length=1, max_length=255)
    primary_key_columns: list[str] = Field(default_factory=list)
    rules: list[dict[str, Any]] = Field(default_factory=list)
    thresholds: dict[str, Any] = Field(default_factory=dict)
    freshness_max_hours: int | None = None
    min_quality_score: float | None = None


class ChangeManifestRequest(BaseModel):
    dataset_id: str
    primary_keys: list[str] = Field(..., min_length=1)
    base_version_id: str | None = None
    target_version_id: str | None = None
    watermark_column: str | None = None
    source_capability: str = "snapshot_diff"


class StageBatchRequest(BaseModel):
    dataset_id: str
    contract_id: str | None = None
    source_version_id: str | None = None
    pipeline_identifier: str = "harts_merge_pipeline"
    idempotency_key: str | None = None
    baseline_metrics: dict[str, float] | None = None


class MergeBatchRequest(BaseModel):
    target_layer: str = Field(default="silver", pattern="^(silver|gold)$")


class RejectResolveRequest(BaseModel):
    action: str = Field(..., pattern="^(correct_and_mark_ready|dismiss|confirm_reject)$")
    corrected_payload: dict[str, Any] | None = None


class DagExecuteRequest(BaseModel):
    pipeline_name: str = Field(..., min_length=1, max_length=255)
    nodes: list[dict[str, Any]] = Field(..., min_length=1)
    dataset_id: str | None = None
    dag_version: int = 1
    idempotency_key: str | None = None
    max_retries: int = Field(default=2, ge=0, le=4)
    resume_run_id: str | None = None


class ApprovalCreateRequest(BaseModel):
    dataset_id: str
    action_type: str = Field(..., min_length=1, max_length=64)
    rationale: str = Field(..., min_length=3)
    plan: dict[str, Any] = Field(default_factory=dict)
    contract_id: str | None = None


class ApprovalDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(approved|rejected)$")
    note: str | None = None


# ---------------------------------------------------------------------------
# Runtime & Adapter Status
# ---------------------------------------------------------------------------

@router.get("/runtime/capabilities")
def runtime_capabilities(_: AuthContext = Depends(require_permission("campaign:read"))):
    return adapters.get_runtime_capabilities()


# ---------------------------------------------------------------------------
# Business Data Contracts
# ---------------------------------------------------------------------------

@router.get("/contracts")
def list_contracts(
    dataset_id: str | None = Query(default=None),
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    q = db.query(HartsDataContract).filter(HartsDataContract.organization_id == ctx.organization.id)
    if dataset_id:
        q = q.filter(HartsDataContract.dataset_id == dataset_id)
    rows = q.order_by(HartsDataContract.created_at.desc()).all()
    return {
        "contracts": [
            {
                "id": c.id,
                "dataset_id": c.dataset_id,
                "name": c.name,
                "version": c.version,
                "primary_key_columns": c.primary_key_columns_json,
                "rules": c.rules_json,
                "thresholds": c.thresholds_json,
                "freshness_max_hours": c.freshness_max_hours,
                "min_quality_score": c.min_quality_score,
                "status": c.status,
                "created_at": c.created_at.isoformat(),
            }
            for c in rows
        ]
    }


@router.post("/contracts")
def create_contract(
    payload: ContractCreateRequest,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
):
    try:
        c = contracts.create_data_contract(
            db,
            org_id=ctx.organization.id,
            user_id=ctx.user.id,
            dataset_id=payload.dataset_id,
            name=payload.name,
            primary_key_columns=payload.primary_key_columns,
            rules=payload.rules,
            thresholds=payload.thresholds,
            freshness_max_hours=payload.freshness_max_hours,
            min_quality_score=payload.min_quality_score,
        )
        record_audit_log(
            db,
            organization_id=ctx.organization.id,
            user_id=ctx.user.id,
            action="harts.contract.created",
            resource_type="harts_data_contract",
            resource_id=c.id,
            details={"dataset_id": c.dataset_id, "version": c.version},
        )
        db.commit()
        return {"id": c.id, "name": c.name, "version": c.version, "status": c.status}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Change Intelligence Engine
# ---------------------------------------------------------------------------

@router.post("/change-manifests")
def run_change_manifest(
    payload: ChangeManifestRequest,
    ctx: AuthContext = Depends(require_permission("agent:run")),
    db: Session = Depends(get_db),
):
    try:
        m = ci.compute_change_manifest(
            db,
            org_id=ctx.organization.id,
            dataset_id=payload.dataset_id,
            primary_keys=payload.primary_keys,
            base_version_id=payload.base_version_id,
            target_version_id=payload.target_version_id,
            watermark_column=payload.watermark_column,
            source_capability=payload.source_capability,
        )
        db.commit()
        return {
            "id": m.id,
            "dataset_id": m.dataset_id,
            "base_version_id": m.base_version_id,
            "target_version_id": m.target_version_id,
            "source_capability": m.source_capability,
            "watermark_column": m.watermark_column,
            "watermark_value": m.watermark_value,
            "inserted_count": m.inserted_count,
            "updated_count": m.updated_count,
            "deleted_count": m.deleted_count,
            "unchanged_count": m.unchanged_count,
            "duplicate_key_count": m.duplicate_key_count,
            "schema_changes": m.schema_changes_json,
            "changed_keys": m.changed_keys_json,
            "created_at": m.created_at.isoformat(),
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/change-manifests")
def list_change_manifests(
    dataset_id: str | None = Query(default=None),
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    q = db.query(HartsChangeManifest).filter(HartsChangeManifest.organization_id == ctx.organization.id)
    if dataset_id:
        q = q.filter(HartsChangeManifest.dataset_id == dataset_id)
    rows = q.order_by(HartsChangeManifest.created_at.desc()).limit(50).all()
    return {
        "manifests": [
            {
                "id": m.id,
                "dataset_id": m.dataset_id,
                "base_version_id": m.base_version_id,
                "target_version_id": m.target_version_id,
                "inserted_count": m.inserted_count,
                "updated_count": m.updated_count,
                "deleted_count": m.deleted_count,
                "unchanged_count": m.unchanged_count,
                "duplicate_key_count": m.duplicate_key_count,
                "schema_changes": m.schema_changes_json,
                "watermark_value": m.watermark_value,
                "created_at": m.created_at.isoformat(),
            }
            for m in rows
        ]
    }


# ---------------------------------------------------------------------------
# Transaction, Staging, Merge, Commits & Rejected Records
# ---------------------------------------------------------------------------

@router.post("/staging/batches")
def create_staging_batch(
    payload: StageBatchRequest,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
):
    try:
        b = tx.stage_dataset_batch(
            db,
            org_id=ctx.organization.id,
            user_id=ctx.user.id,
            dataset_id=payload.dataset_id,
            contract_id=payload.contract_id,
            source_version_id=payload.source_version_id,
            pipeline_identifier=payload.pipeline_identifier,
            idempotency_key=payload.idempotency_key,
            baseline_metrics=payload.baseline_metrics,
        )
        db.commit()
        return {
            "id": b.id,
            "dataset_id": b.dataset_id,
            "contract_id": b.contract_id,
            "status": b.status,
            "idempotency_key": b.idempotency_key,
            "valid_row_count": b.valid_row_count,
            "rejected_row_count": b.rejected_row_count,
            "warnings": b.warnings_json,
            "validation_summary": b.validation_summary_json,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/staging/batches")
def list_staging_batches(
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(HartsStagingBatch)
        .filter(HartsStagingBatch.organization_id == ctx.organization.id)
        .order_by(HartsStagingBatch.created_at.desc())
        .limit(50)
        .all()
    )
    return {
        "batches": [
            {
                "id": b.id,
                "dataset_id": b.dataset_id,
                "contract_id": b.contract_id,
                "status": b.status,
                "valid_row_count": b.valid_row_count,
                "rejected_row_count": b.rejected_row_count,
                "warnings": b.warnings_json,
                "target_version_id": b.target_version_id,
                "created_at": b.created_at.isoformat(),
            }
            for b in rows
        ]
    }


@router.post("/staging/batches/{batch_id}/merge")
def merge_staging_batch(
    batch_id: str,
    payload: MergeBatchRequest,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
):
    try:
        commit = tx.merge_and_commit_batch(
            db,
            org_id=ctx.organization.id,
            user_id=ctx.user.id,
            batch_id=batch_id,
            target_layer=payload.target_layer,
        )
        db.commit()
        return {
            "commit_id": commit.id,
            "dataset_id": commit.dataset_id,
            "previous_version_id": commit.previous_version_id,
            "committed_version_id": commit.committed_version_id,
            "storage_format": commit.storage_format,
            "acid_guarantees": commit.acid_guarantees,
            "isolation_note": commit.isolation_note,
            "checksum_sha256": commit.checksum_sha256,
            "rows_merged": commit.rows_merged,
            "rows_rejected": commit.rows_rejected,
            "status": commit.status,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/commits")
def list_commits(
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(HartsExecutionCommit)
        .filter(HartsExecutionCommit.organization_id == ctx.organization.id)
        .order_by(HartsExecutionCommit.created_at.desc())
        .limit(50)
        .all()
    )
    return {
        "commits": [
            {
                "id": c.id,
                "dataset_id": c.dataset_id,
                "batch_id": c.batch_id,
                "previous_version_id": c.previous_version_id,
                "committed_version_id": c.committed_version_id,
                "storage_format": c.storage_format,
                "acid_guarantees": c.acid_guarantees,
                "isolation_note": c.isolation_note,
                "rows_merged": c.rows_merged,
                "rows_rejected": c.rows_rejected,
                "status": c.status,
                "created_at": c.created_at.isoformat(),
            }
            for c in rows
        ]
    }


@router.post("/commits/{commit_id}/rollback")
def rollback_execution_commit(
    commit_id: str,
    ctx: AuthContext = Depends(require_permission("agent:approve")),
    db: Session = Depends(get_db),
):
    try:
        res = tx.rollback_commit(db, org_id=ctx.organization.id, user_id=ctx.user.id, commit_id=commit_id)
        db.commit()
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/rejected-records")
def list_rejected_records(
    dataset_id: str | None = Query(default=None),
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    q = db.query(HartsRejectedRecord).filter(HartsRejectedRecord.organization_id == ctx.organization.id)
    if dataset_id:
        q = q.filter(HartsRejectedRecord.dataset_id == dataset_id)
    rows = q.order_by(HartsRejectedRecord.created_at.desc()).limit(100).all()
    return {
        "records": [
            {
                "id": r.id,
                "dataset_id": r.dataset_id,
                "batch_id": r.batch_id,
                "record_identifier": r.record_identifier,
                "source_identifier": r.source_identifier,
                "pipeline_identifier": r.pipeline_identifier,
                "failed_rule": r.failed_rule,
                "rejection_reason": r.rejection_reason,
                "processing_attempt": r.processing_attempt,
                "recoverability_status": r.recoverability_status,
                "resolution_status": r.resolution_status,
                "payload": r.payload_json,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }


@router.post("/rejected-records/{record_id}/resolve")
def resolve_rejected(
    record_id: str,
    payload: RejectResolveRequest,
    ctx: AuthContext = Depends(require_permission("agent:approve")),
    db: Session = Depends(get_db),
):
    try:
        r = tx.resolve_rejected_record(
            db,
            org_id=ctx.organization.id,
            user_id=ctx.user.id,
            record_id=record_id,
            action=payload.action,
            corrected_payload=payload.corrected_payload,
        )
        db.commit()
        return {"id": r.id, "resolution_status": r.resolution_status, "recoverability_status": r.recoverability_status}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Deterministic DAG Execution Engine
# ---------------------------------------------------------------------------

@router.post("/dags/execute")
def execute_dag_endpoint(
    payload: DagExecuteRequest,
    ctx: AuthContext = Depends(require_permission("agent:run")),
    db: Session = Depends(get_db),
):
    try:
        run = dag_exec.execute_dag(
            db,
            org_id=ctx.organization.id,
            user_id=ctx.user.id,
            pipeline_name=payload.pipeline_name,
            nodes=payload.nodes,
            dataset_id=payload.dataset_id,
            dag_version=payload.dag_version,
            idempotency_key=payload.idempotency_key,
            max_retries=payload.max_retries,
            resume_run_id=payload.resume_run_id,
        )
        db.commit()
        return {
            "id": run.id,
            "pipeline_name": run.pipeline_name,
            "dag_version": run.dag_version,
            "engine_name": run.engine_name,
            "execution_order": run.execution_order_json,
            "task_states": run.task_states_json,
            "checkpoints": run.checkpoint_json,
            "status": run.status,
            "cancelled": run.cancelled,
            "error": run.error,
            "started_at": run.started_at.isoformat(),
            "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/dags/runs")
def list_dag_runs(
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(HartsDagExecution)
        .filter(HartsDagExecution.organization_id == ctx.organization.id)
        .order_by(HartsDagExecution.started_at.desc())
        .limit(50)
        .all()
    )
    return {
        "runs": [
            {
                "id": r.id,
                "pipeline_name": r.pipeline_name,
                "dag_version": r.dag_version,
                "engine_name": r.engine_name,
                "execution_order": r.execution_order_json,
                "task_states": r.task_states_json,
                "checkpoints": r.checkpoint_json,
                "status": r.status,
                "cancelled": r.cancelled,
                "error": r.error,
                "started_at": r.started_at.isoformat(),
            }
            for r in rows
        ]
    }


@router.post("/dags/runs/{run_id}/cancel")
def cancel_dag_run(
    run_id: str,
    ctx: AuthContext = Depends(require_permission("agent:approve")),
    db: Session = Depends(get_db),
):
    try:
        r = dag_exec.cancel_dag_execution(db, org_id=ctx.organization.id, run_id=run_id)
        db.commit()
        return {"id": r.id, "status": r.status, "cancelled": r.cancelled}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# AI Advisory Recommendations & Immutable Plan-Bound Approvals
# ---------------------------------------------------------------------------

@router.get("/datasets/{dataset_id}/recommendations")
def get_recommendations(
    dataset_id: str,
    ctx: AuthContext = Depends(require_permission("agent:run")),
    db: Session = Depends(get_db),
):
    try:
        res = ai_gov.generate_advisory_recommendations(db, org_id=ctx.organization.id, dataset_id=dataset_id)
        db.commit()
        return res
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/approvals")
def list_approvals(
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(HartsApprovalRequest)
        .filter(HartsApprovalRequest.organization_id == ctx.organization.id)
        .order_by(HartsApprovalRequest.created_at.desc())
        .limit(50)
        .all()
    )
    return {
        "approvals": [
            {
                "id": a.id,
                "dataset_id": a.dataset_id,
                "dataset_version_id": a.dataset_version_id,
                "risk_level": a.risk_level,
                "action_type": a.action_type,
                "rationale": a.rationale,
                "plan": a.plan_json,
                "plan_hash": a.plan_hash,
                "status": a.status,
                "decision_note": a.decision_note,
                "created_at": a.created_at.isoformat(),
            }
            for a in rows
        ]
    }


@router.post("/approvals")
def create_approval(
    payload: ApprovalCreateRequest,
    ctx: AuthContext = Depends(require_permission("agent:run")),
    db: Session = Depends(get_db),
):
    try:
        req = ai_gov.create_approval_request(
            db,
            org_id=ctx.organization.id,
            user_id=ctx.user.id,
            dataset_id=payload.dataset_id,
            action_type=payload.action_type,
            rationale=payload.rationale,
            plan=payload.plan,
            contract_id=payload.contract_id,
        )
        db.commit()
        return {
            "id": req.id,
            "risk_level": req.risk_level,
            "plan_hash": req.plan_hash,
            "dataset_version_id": req.dataset_version_id,
            "status": req.status,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/approvals/{approval_id}/decide")
def decide_approval(
    approval_id: str,
    payload: ApprovalDecisionRequest,
    ctx: AuthContext = Depends(require_permission("agent:approve")),
    db: Session = Depends(get_db),
):
    try:
        req = ai_gov.verify_and_decide_approval(
            db,
            org_id=ctx.organization.id,
            user_id=ctx.user.id,
            approval_id=approval_id,
            decision=payload.decision,
            note=payload.note,
        )
        db.commit()
        return {"id": req.id, "status": req.status, "decision_note": req.decision_note}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/approvals/{approval_id}/execute")
def execute_approval(
    approval_id: str,
    ctx: AuthContext = Depends(require_permission("agent:approve")),
    db: Session = Depends(get_db),
):
    try:
        res = ai_gov.execute_approved_plan(
            db,
            org_id=ctx.organization.id,
            user_id=ctx.user.id,
            approval_id=approval_id,
        )
        db.commit()
        return res
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
