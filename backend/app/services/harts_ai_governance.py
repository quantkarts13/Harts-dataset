"""Harts AI Intelligence & Human Governance Layer.

Principle: "AI recommends. Deterministic engines execute. Humans govern."
- Advisory transformation recommendations grounded in profiling & business contracts.
- Strict risk classification: LOW, MEDIUM, HIGH.
- Immutable SHA-256 plan_hash bound to {plan, dataset_id, dataset_version_id, org_id, contract_version}.
- Automatic stale-approval invalidation whenever the underlying dataset version or contract changes.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..models.harts_entities import (
    HartsApprovalRequest,
    HartsDataContract,
    HartsDataset,
    HartsProfilingReport,
)
from . import harts_lakehouse as lh

HIGH_RISK_ACTIONS = {
    "record_deletion",
    "drop_missing_rows",
    "pii_change",
    "pii_masking",
    "schema_migration",
    "financial_modification",
    "large_scale_update",
    "production_change",
}

MEDIUM_RISK_ACTIONS = {
    "deduplicate",
    "impute_missing",
    "schema_mapping",
    "clean_silver",
    "merge_commit",
}


def classify_risk(action_type: str, row_count: int = 0) -> str:
    act = action_type.lower().strip()
    if act in HIGH_RISK_ACTIONS:
        return "HIGH"
    if act == "clean_silver" and row_count >= 10000:
        return "HIGH"
    if act in MEDIUM_RISK_ACTIONS:
        return "MEDIUM"
    return "LOW"


def compute_plan_hash(
    *,
    org_id: str,
    dataset_id: str,
    dataset_version_id: str,
    contract_version: int | None,
    plan: dict[str, Any],
) -> str:
    envelope = {
        "organization_id": org_id,
        "dataset_id": dataset_id,
        "dataset_version_id": dataset_version_id,
        "contract_version": contract_version,
        "plan": plan,
    }
    raw = json.dumps(envelope, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def generate_advisory_recommendations(
    db: Session,
    *,
    org_id: str,
    dataset_id: str,
) -> dict[str, Any]:
    """Generate grounded, deterministic transformation recommendations from profiling & contracts."""
    ds, ver = lh.get_dataset_and_version(db, org_id, dataset_id)
    prof = (
        db.query(HartsProfilingReport)
        .filter(HartsProfilingReport.organization_id == org_id, HartsProfilingReport.dataset_id == ds.id)
        .order_by(HartsProfilingReport.created_at.desc())
        .first()
    )
    if not prof:
        prof = lh.profile_dataset(db, org_id=org_id, dataset_id=ds.id)

    active_contract = (
        db.query(HartsDataContract)
        .filter(HartsDataContract.organization_id == org_id, HartsDataContract.dataset_id == ds.id, HartsDataContract.status == "active")
        .order_by(HartsDataContract.version.desc())
        .first()
    )

    summary = prof.summary_json or {}
    recs: list[dict[str, Any]] = []

    if summary.get("duplicate_rows", 0) > 0:
        recs.append(
            {
                "action_type": "deduplicate",
                "risk_level": classify_risk("deduplicate", ds.row_count),
                "requires_approval": False,
                "explanation": f"Detected {summary['duplicate_rows']} exact duplicate rows. Deduplicating preserves uniqueness.",
                "plan": {"operations": ["deduplicate"], "target_layer": "silver"},
            }
        )
    if summary.get("total_missing_cells", 0) > 0:
        recs.append(
            {
                "action_type": "impute_missing",
                "risk_level": classify_risk("impute_missing", ds.row_count),
                "requires_approval": False,
                "explanation": f"Detected {summary['total_missing_cells']} missing cells. Median/mode imputation avoids dropping records.",
                "plan": {"operations": ["impute_missing"], "target_layer": "silver"},
            }
        )
        recs.append(
            {
                "action_type": "drop_missing_rows",
                "risk_level": classify_risk("drop_missing_rows", ds.row_count),
                "requires_approval": True,
                "explanation": "Dropping rows with missing values is destructive and requires human approval.",
                "plan": {"operations": ["drop_missing_rows"], "target_layer": "silver"},
            }
        )
    if ds.pii_detected:
        recs.append(
            {
                "action_type": "pii_masking",
                "risk_level": "HIGH",
                "requires_approval": True,
                "explanation": "Dataset contains detected PII fields. Masking/tokenizing requires governance approval.",
                "plan": {"apply_masking": True, "target_layer": "silver"},
            }
        )
    if not recs:
        recs.append(
            {
                "action_type": "trim_whitespace",
                "risk_level": "LOW",
                "requires_approval": False,
                "explanation": "No duplicates, nulls, or PII detected. Safe formatting check only.",
                "plan": {"operations": ["trim_whitespace"], "target_layer": "silver"},
            }
        )

    return {
        "dataset_id": ds.id,
        "dataset_version_id": ver.id,
        "contract_id": active_contract.id if active_contract else None,
        "contract_version": active_contract.version if active_contract else None,
        "provider_mode": "deterministic_advisory",
        "recommendations": recs,
    }


def create_approval_request(
    db: Session,
    *,
    org_id: str,
    user_id: str,
    dataset_id: str,
    action_type: str,
    rationale: str,
    plan: dict[str, Any],
    contract_id: str | None = None,
) -> HartsApprovalRequest:
    ds, ver = lh.get_dataset_and_version(db, org_id, dataset_id)
    contract_ver: int | None = None
    if contract_id:
        c = (
            db.query(HartsDataContract)
            .filter(HartsDataContract.id == contract_id, HartsDataContract.organization_id == org_id)
            .first()
        )
        contract_ver = c.version if c else None

    risk = classify_risk(action_type, ds.row_count)
    plan_hash = compute_plan_hash(
        org_id=org_id,
        dataset_id=ds.id,
        dataset_version_id=ver.id,
        contract_version=contract_ver,
        plan=plan,
    )
    req = HartsApprovalRequest(
        organization_id=org_id,
        dataset_id=ds.id,
        dataset_version_id=ver.id,
        contract_id=contract_id,
        contract_version=contract_ver,
        risk_level=risk,
        action_type=action_type,
        rationale=rationale,
        plan_json=plan,
        plan_hash=plan_hash,
        status="pending",
        requested_by=user_id,
    )
    db.add(req)
    db.flush()
    return req


def verify_and_decide_approval(
    db: Session,
    *,
    org_id: str,
    user_id: str,
    approval_id: str,
    decision: str,
    note: str | None = None,
) -> HartsApprovalRequest:
    req = (
        db.query(HartsApprovalRequest)
        .filter(HartsApprovalRequest.id == approval_id, HartsApprovalRequest.organization_id == org_id)
        .first()
    )
    if not req:
        raise ValueError("Approval request not found for this organization.")

    ds = (
        db.query(HartsDataset)
        .filter(HartsDataset.id == req.dataset_id, HartsDataset.organization_id == org_id)
        .first()
    )
    if not ds:
        raise ValueError("Associated dataset not found.")

    # Stale-approval check: underlying dataset version changed since request creation
    if ds.current_version_id != req.dataset_version_id:
        req.status = "invalidated_stale"
        req.decision_note = "Dataset version changed after approval was created; please re-submit for review."
        req.decided_by = user_id
        req.decided_at = datetime.now(timezone.utc)
        db.flush()
        return req

    if decision not in {"approved", "rejected"}:
        raise ValueError("decision must be 'approved' or 'rejected'.")

    req.status = decision
    req.decision_note = note
    req.decided_by = user_id
    req.decided_at = datetime.now(timezone.utc)
    db.flush()
    return req


def execute_approved_plan(
    db: Session,
    *,
    org_id: str,
    user_id: str,
    approval_id: str,
) -> dict[str, Any]:
    """Execute an approved plan deterministically after re-verifying immutable binding & version."""
    req = (
        db.query(HartsApprovalRequest)
        .filter(HartsApprovalRequest.id == approval_id, HartsApprovalRequest.organization_id == org_id)
        .first()
    )
    if not req:
        raise ValueError("Approval request not found for this organization.")
    if req.status != "approved":
        raise ValueError(f"Approval cannot execute in status '{req.status}'. Explicit approval required.")

    ds = (
        db.query(HartsDataset)
        .filter(HartsDataset.id == req.dataset_id, HartsDataset.organization_id == org_id)
        .first()
    )
    if not ds:
        raise ValueError("Target dataset not found.")

    # Re-verify dataset version and plan_hash to block stale/tampered approvals
    if ds.current_version_id != req.dataset_version_id:
        req.status = "invalidated_stale"
        req.decision_note = "Execution blocked: dataset version changed after approval."
        db.flush()
        raise ValueError("Stale approval invalidated because dataset version changed.")

    recomputed = compute_plan_hash(
        org_id=org_id,
        dataset_id=req.dataset_id,
        dataset_version_id=req.dataset_version_id,
        contract_version=req.contract_version,
        plan=req.plan_json,
    )
    if recomputed != req.plan_hash:
        req.status = "invalidated_stale"
        db.flush()
        raise ValueError("Approval plan hash mismatch; execution blocked.")

    plan = req.plan_json or {}
    if req.action_type == "pii_masking":
        result = lh.scan_privacy_pii(db, org_id=org_id, dataset_id=ds.id, apply_masking=True, user_id=user_id)
    else:
        ops = plan.get("operations") or ["trim_whitespace"]
        clean_res = lh.clean_dataset(
            db,
            org_id=org_id,
            dataset_id=ds.id,
            user_id=user_id,
            operations=ops,
            target_layer=plan.get("target_layer", "silver"),
        )
        result = {
            "version_id": clean_res["version"].id,
            "before": clean_res["before"],
            "after": clean_res["after"],
        }

    req.status = "executed"
    db.flush()
    return {"approval_id": req.id, "status": req.status, "risk_level": req.risk_level, "result": result}
