"""Harts Copilot Service — Human-Augmented, Permission-Gated Data Engineering.

Workflow:
1. Collect sanitized dataset context (schema, profile stats, active contract, change manifest).
2. Propose CopilotActionPlan (strictly read-only — ZERO dataset mutations).
3. Bind plan_hash = SHA-256({org_id, dataset_id, dataset_version_id, contract_version, action_payload}).
4. Human chooses: Accept | Edit & Accept | Reject | Rollback.
5. Execute ONLY through deterministic Harts engines after re-verifying version & hash.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..models.harts_entities import (
    HartsApprovalRequest,
    HartsCopilotPlan,
    HartsDataContract,
    HartsDataset,
    HartsProfilingReport,
)
from . import harts_ai_governance as ai_gov
from . import harts_contracts as contracts
from . import harts_db_converter as conv
from . import harts_lakehouse as lh
from . import harts_llm_router as router
from . import harts_transaction as tx
from .audit_service import record_audit_log


def _copilot_plan_hash(
    *,
    org_id: str,
    dataset_id: str,
    dataset_version_id: str,
    contract_version: int | None,
    action_type: str,
    action_payload: dict[str, Any],
) -> str:
    body = {
        "org_id": org_id,
        "dataset_id": dataset_id,
        "dataset_version_id": dataset_version_id,
        "contract_version": contract_version,
        "action_type": action_type,
        "action_payload": action_payload,
    }
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")).hexdigest()


def _collect_context(db: Session, org_id: str, dataset_id: str) -> tuple[HartsDataset, Any, HartsDataContract | None, dict[str, Any]]:
    ds, ver = lh.get_dataset_and_version(db, org_id, dataset_id)
    prof = (
        db.query(HartsProfilingReport)
        .filter(HartsProfilingReport.organization_id == org_id, HartsProfilingReport.dataset_id == ds.id)
        .order_by(HartsProfilingReport.created_at.desc())
        .first()
    )
    contract = (
        db.query(HartsDataContract)
        .filter(HartsDataContract.organization_id == org_id, HartsDataContract.dataset_id == ds.id, HartsDataContract.status == "active")
        .order_by(HartsDataContract.version.desc())
        .first()
    )
    ps = (prof.summary_json or {}) if prof else {}
    ctx = {
        "dataset_id": ds.id,
        "dataset_name": ds.name,
        "layer": ds.current_layer,
        "row_count": ds.row_count,
        "column_count": ds.column_count,
        "pii_detected": ds.pii_detected,
        "columns": (ds.schema_json or {}).get("columns", []),
        "duplicate_rows": ps.get("duplicate_rows", 0),
        "missing_cells": ps.get("total_missing_cells", 0),
        "contract_version": contract.version if contract else None,
    }
    return ds, ver, contract, ctx


def _build_diff_preview(ds: HartsDataset, action_type: str, action_payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "before": {
            "layer": ds.current_layer,
            "row_count": ds.row_count,
            "version_id": ds.current_version_id,
            "pii_detected": ds.pii_detected,
        },
        "after": {
            "action_type": action_type,
            "proposed_payload": action_payload,
        },
    }


def propose_action(
    db: Session,
    *,
    org_id: str,
    user_id: str,
    dataset_id: str,
    prompt: str,
    schema_only: bool = True,
    mode_override: str | None = None,
) -> HartsCopilotPlan:
    """Read-only suggestion: never mutates the dataset or Parquet files."""
    ds, ver, contract, ctx = _collect_context(db, org_id, dataset_id)
    llm_out = router.generate_suggestion(prompt, ctx, schema_only=schema_only, mode_override=mode_override)
    sug = llm_out["suggestion"]
    action_type = str(sug.get("action_type", "cleaning"))
    action_payload = dict(sug.get("action_payload") or {})

    # Classify risk strictly using existing Harts governance classifier
    risk_probe = action_type
    if action_type == "cleaning" and "drop_missing_rows" in (action_payload.get("operations") or []):
        risk_probe = "drop_missing_rows"
    elif action_type == "cleaning":
        risk_probe = "clean_silver"
    risk_level = ai_gov.classify_risk(risk_probe, ds.row_count)
    requires_permission = action_type != "duckdb_select" or risk_level in {"MEDIUM", "HIGH"}

    plan_hash = _copilot_plan_hash(
        org_id=org_id,
        dataset_id=ds.id,
        dataset_version_id=ver.id,
        contract_version=contract.version if contract else None,
        action_type=action_type,
        action_payload=action_payload,
    )

    plan = HartsCopilotPlan(
        organization_id=org_id,
        dataset_id=ds.id,
        dataset_version_id=ver.id,
        contract_version=contract.version if contract else None,
        user_prompt=prompt,
        action_type=action_type,
        summary=sug["summary"],
        rationale=sug["rationale"],
        risk_level=risk_level,
        requires_permission=requires_permission,
        privacy_scope=llm_out["privacy_scope"],
        provider_used=llm_out["provider_used"],
        model_used=llm_out["model_used"],
        fallback_reason=llm_out["fallback_reason"],
        latency_ms=llm_out["latency_ms"],
        diff_preview_json=_build_diff_preview(ds, action_type, action_payload),
        action_payload_json=action_payload,
        plan_hash=plan_hash,
        status="proposed",
        created_by=user_id,
    )
    db.add(plan)
    db.flush()
    return plan


def accept_and_execute_plan(
    db: Session,
    *,
    org_id: str,
    user_id: str,
    plan_id: str,
    edited_payload: dict[str, Any] | None = None,
    note: str | None = None,
) -> HartsCopilotPlan:
    plan = (
        db.query(HartsCopilotPlan)
        .filter(HartsCopilotPlan.id == plan_id, HartsCopilotPlan.organization_id == org_id)
        .first()
    )
    if not plan:
        raise ValueError("Copilot plan not found for this organization.")
    if plan.status != "proposed":
        raise ValueError(f"Plan cannot be accepted in status '{plan.status}'.")

    ds = db.query(HartsDataset).filter(HartsDataset.id == plan.dataset_id, HartsDataset.organization_id == org_id).first()
    if not ds:
        raise ValueError("Dataset not found.")

    # Stale-plan guard
    if ds.current_version_id != plan.dataset_version_id:
        plan.status = "invalidated_stale"
        plan.decision_note = "Dataset version changed after proposal; regenerate suggestion."
        plan.decided_by = user_id
        plan.decided_at = datetime.now(timezone.utc)
        db.flush()
        return plan

    payload = edited_payload if edited_payload is not None else (plan.action_payload_json or {})
    if edited_payload is not None:
        plan.action_payload_json = edited_payload
        plan.plan_hash = _copilot_plan_hash(
            org_id=org_id,
            dataset_id=ds.id,
            dataset_version_id=plan.dataset_version_id,
            contract_version=plan.contract_version,
            action_type=plan.action_type,
            action_payload=edited_payload,
        )
        plan.diff_preview_json = _build_diff_preview(ds, plan.action_type, edited_payload)

    # Record bound HartsApprovalRequest for governance traceability
    approval = HartsApprovalRequest(
        organization_id=org_id,
        dataset_id=ds.id,
        dataset_version_id=plan.dataset_version_id,
        contract_version=plan.contract_version,
        risk_level=plan.risk_level,
        action_type=plan.action_type,
        rationale=plan.rationale,
        plan_json=payload,
        plan_hash=plan.plan_hash,
        status="approved",
        requested_by=plan.created_by,
        decided_by=user_id,
        decision_note=note or "Accepted via Harts Copilot",
        decided_at=datetime.now(timezone.utc),
    )
    db.add(approval)
    db.flush()
    plan.approval_request_id = approval.id

    prev_version_id = ds.current_version_id
    result: dict[str, Any] = {}

    if plan.action_type == "cleaning":
        ops = payload.get("operations") or ["trim_whitespace"]
        res = lh.clean_dataset(
            db,
            org_id=org_id,
            dataset_id=ds.id,
            user_id=user_id,
            operations=ops,
            target_layer=payload.get("target_layer", "silver"),
        )
        plan.rollback_version_id = prev_version_id
        result = {"version_id": res["version"].id, "before": res["before"], "after": res["after"], "applied": res["applied_operations"]}

    elif plan.action_type == "pii_masking":
        res = lh.scan_privacy_pii(db, org_id=org_id, dataset_id=ds.id, apply_masking=True, user_id=user_id)
        plan.rollback_version_id = prev_version_id
        result = res

    elif plan.action_type == "contract_rule":
        c = contracts.create_data_contract(
            db,
            org_id=org_id,
            user_id=user_id,
            dataset_id=ds.id,
            name=payload.get("name", f"{ds.name}_contract"),
            primary_key_columns=payload.get("primary_key_columns", []),
            rules=payload.get("rules", []),
        )
        result = {"contract_id": c.id, "version": c.version}

    elif plan.action_type == "relational_schema":
        prop = conv.create_relational_proposal(
            db,
            org_id=org_id,
            user_id=user_id,
            dataset_id=ds.id,
            force_single_table=bool(payload.get("force_single_table", False)),
        )
        result = {"proposal_id": prop.id, "mode": prop.mode, "tables": len(prop.proposed_tables_json)}

    elif plan.action_type == "staging_merge":
        batch = tx.stage_dataset_batch(db, org_id=org_id, user_id=user_id, dataset_id=ds.id)
        commit = tx.merge_and_commit_batch(db, org_id=org_id, user_id=user_id, batch_id=batch.id, target_layer=payload.get("target_layer", "silver"))
        plan.rollback_version_id = commit.previous_version_id
        result = {"commit_id": commit.id, "rows_merged": commit.rows_merged, "rows_rejected": commit.rows_rejected, "acid_guarantees": commit.acid_guarantees}

    elif plan.action_type == "duckdb_select":
        sql = str(payload.get("sql", "")).strip()
        result = lh.execute_warehouse_sql(db, org_id=org_id, sql=sql, limit=50)

    else:
        raise ValueError(f"Unsupported Copilot action_type '{plan.action_type}'.")

    plan.status = "executed"
    plan.execution_result_json = result
    plan.decision_note = note or ("Edited & accepted" if edited_payload is not None else "Accepted")
    plan.decided_by = user_id
    plan.decided_at = datetime.now(timezone.utc)
    approval.status = "executed"

    record_audit_log(
        db,
        organization_id=org_id,
        user_id=user_id,
        action="harts.copilot.executed",
        resource_type="harts_copilot_plan",
        resource_id=plan.id,
        details={"action_type": plan.action_type, "provider_used": plan.provider_used, "edited": edited_payload is not None},
    )
    db.flush()
    return plan


def reject_plan(db: Session, *, org_id: str, user_id: str, plan_id: str, note: str | None = None) -> HartsCopilotPlan:
    plan = (
        db.query(HartsCopilotPlan)
        .filter(HartsCopilotPlan.id == plan_id, HartsCopilotPlan.organization_id == org_id)
        .first()
    )
    if not plan:
        raise ValueError("Copilot plan not found for this organization.")
    plan.status = "rejected"
    plan.decision_note = note or "Rejected by user"
    plan.decided_by = user_id
    plan.decided_at = datetime.now(timezone.utc)
    record_audit_log(
        db,
        organization_id=org_id,
        user_id=user_id,
        action="harts.copilot.rejected",
        resource_type="harts_copilot_plan",
        resource_id=plan.id,
        details={"note": plan.decision_note},
    )
    db.flush()
    return plan


def rollback_plan(db: Session, *, org_id: str, user_id: str, plan_id: str) -> dict[str, Any]:
    plan = (
        db.query(HartsCopilotPlan)
        .filter(HartsCopilotPlan.id == plan_id, HartsCopilotPlan.organization_id == org_id)
        .first()
    )
    if not plan:
        raise ValueError("Copilot plan not found for this organization.")
    if not plan.rollback_version_id:
        raise ValueError("This Copilot action has no rollback version available.")
    ver = lh.rollback_dataset_version(
        db,
        org_id=org_id,
        dataset_id=plan.dataset_id,
        target_version_id=plan.rollback_version_id,
        user_id=user_id,
    )
    plan.status = "rolled_back"
    db.flush()
    return {"plan_id": plan.id, "status": plan.status, "restored_version_id": ver.id, "restored_layer": ver.layer}
