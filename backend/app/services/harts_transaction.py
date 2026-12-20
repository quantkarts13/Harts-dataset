"""Harts Transaction, Merge & Rejection Engine.

Implements deterministic:
- Staging batches (validates schema & business data contract rules)
- Row-level HartsRejectedRecord provenance (record id, source, pipeline, tenant, reason, failed rule, attempt, recoverability)
- Stage-to-target merge into Silver/Gold Parquet via atomic temp-file swap
- Immutable HartsExecutionCommit audit ledger (explicitly reporting acid_guarantees=False on plain Parquet)
- Idempotent replay by idempotency_key
- Rollback / compensating recovery to previous committed version
"""

from __future__ import annotations

import hashlib
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy.orm import Session

from ..models.harts_entities import (
    HartsDataContract,
    HartsDataset,
    HartsExecutionCommit,
    HartsLineageEdge,
    HartsRejectedRecord,
    HartsStagingBatch,
)
from . import harts_contracts as contracts
from . import harts_lakehouse as lh


def _write_parquet_atomic(df: pd.DataFrame, target_path: Path) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_suffix(f".tmp.{uuid.uuid4().hex}.parquet")
    df.to_parquet(tmp_path, index=False)
    os.replace(tmp_path, target_path)


def stage_dataset_batch(
    db: Session,
    *,
    org_id: str,
    user_id: str,
    dataset_id: str,
    contract_id: str | None = None,
    source_version_id: str | None = None,
    pipeline_identifier: str = "harts_merge_pipeline",
    idempotency_key: str | None = None,
    baseline_metrics: dict[str, float] | None = None,
) -> HartsStagingBatch:
    ds, ver = lh.get_dataset_and_version(db, org_id, dataset_id, source_version_id)
    idem = idempotency_key or hashlib.sha256(f"{org_id}:{ds.id}:{ver.id}:{contract_id or 'none'}".encode("utf-8")).hexdigest()[:32]

    existing = (
        db.query(HartsStagingBatch)
        .filter(
            HartsStagingBatch.organization_id == org_id,
            HartsStagingBatch.idempotency_key == idem,
        )
        .first()
    )
    if existing:
        return existing

    df = lh.load_version_df(ver)
    contract: HartsDataContract | None = None
    if contract_id:
        contract = (
            db.query(HartsDataContract)
            .filter(
                HartsDataContract.id == contract_id,
                HartsDataContract.organization_id == org_id,
                HartsDataContract.dataset_id == ds.id,
            )
            .first()
        )
        if not contract:
            raise ValueError("Data contract not found for this organization and dataset.")

    if contract is not None:
        val_res = contracts.evaluate_contract_on_df(df, contract, baseline_metrics=baseline_metrics)
        valid_df = val_res["valid_df"]
        rejected_entries = val_res["rejected_entries"]
        warnings = val_res["warnings"]
        summary = {
            "contract_id": contract.id,
            "contract_version": contract.version,
            "rule_summary": val_res["rule_summary"],
            "valid_count": val_res["valid_count"],
            "rejected_count": val_res["rejected_count"],
        }
    else:
        valid_df = df.copy()
        rejected_entries = []
        warnings = []
        summary = {"contract_id": None, "valid_count": int(len(valid_df)), "rejected_count": 0}

    stage_dir = lh._dataset_dir(org_id, ds.id) / "staging"
    stage_path = stage_dir / f"batch_{idem[:16]}.parquet"
    _write_parquet_atomic(valid_df, stage_path)

    batch = HartsStagingBatch(
        organization_id=org_id,
        dataset_id=ds.id,
        contract_id=contract.id if contract else None,
        source_version_id=ver.id,
        idempotency_key=idem,
        staging_parquet_path=str(stage_path),
        status="staged_with_rejections" if rejected_entries else "staged",
        valid_row_count=int(len(valid_df)),
        rejected_row_count=len(rejected_entries),
        conflict_count=0,
        warnings_json=warnings,
        validation_summary_json=summary,
        created_by=user_id,
    )
    db.add(batch)
    db.flush()

    for entry in rejected_entries:
        db.add(
            HartsRejectedRecord(
                organization_id=org_id,
                dataset_id=ds.id,
                batch_id=batch.id,
                record_identifier=entry["record_identifier"],
                source_identifier=f"dataset:{ds.id}@v{ver.version_number}",
                pipeline_identifier=pipeline_identifier,
                failed_rule=entry["failed_rule"],
                rejection_reason=entry["rejection_reason"],
                processing_attempt=1,
                recoverability_status="correctable",
                payload_json=entry["payload"],
                resolution_status="quarantined",
            )
        )
    db.flush()
    return batch


def merge_and_commit_batch(
    db: Session,
    *,
    org_id: str,
    user_id: str,
    batch_id: str,
    target_layer: str = "silver",
) -> HartsExecutionCommit:
    batch = (
        db.query(HartsStagingBatch)
        .filter(HartsStagingBatch.id == batch_id, HartsStagingBatch.organization_id == org_id)
        .first()
    )
    if not batch:
        raise ValueError("Staging batch not found for this organization.")

    if batch.status == "committed":
        existing_commit = (
            db.query(HartsExecutionCommit)
            .filter(
                HartsExecutionCommit.batch_id == batch.id,
                HartsExecutionCommit.organization_id == org_id,
            )
            .first()
        )
        if existing_commit:
            return existing_commit

    if not batch.staging_parquet_path or not Path(batch.staging_parquet_path).exists():
        raise ValueError("Staging Parquet artifact is missing; cannot merge.")

    ds = (
        db.query(HartsDataset)
        .filter(HartsDataset.id == batch.dataset_id, HartsDataset.organization_id == org_id)
        .first()
    )
    if not ds:
        raise ValueError("Target dataset not found.")

    previous_version_id = ds.current_version_id
    valid_df = pd.read_parquet(batch.staging_parquet_path)

    new_ver = lh._save_new_version(
        db,
        dataset=ds,
        df=valid_df,
        layer=target_layer,
        user_id=user_id,
        operation_summary=f"tx_merge batch={batch.id[:8]} ({batch.valid_row_count} valid, {batch.rejected_row_count} rejected)",
        parent_version_id=previous_version_id,
    )

    batch.target_version_id = new_ver.id
    batch.status = "committed"
    batch.committed_at = datetime.now(timezone.utc)

    # Explicitly document plain Parquet semantics (no false ACID claims)
    commit = HartsExecutionCommit(
        organization_id=org_id,
        dataset_id=ds.id,
        batch_id=batch.id,
        previous_version_id=previous_version_id,
        committed_version_id=new_ver.id,
        storage_format="parquet",
        acid_guarantees=False,
        isolation_note="temp_swap_atomic_rename (enable Delta Lake/Iceberg for multi-writer ACID)",
        checksum_sha256=new_ver.checksum_sha256,
        rows_merged=int(len(valid_df)),
        rows_rejected=batch.rejected_row_count,
        status="committed",
        committed_by=user_id,
    )
    db.add(commit)
    db.add(
        HartsLineageEdge(
            organization_id=org_id,
            source_dataset_id=ds.id,
            target_dataset_id=ds.id,
            operation="tx_merge_commit",
            details_json={
                "batch_id": batch.id,
                "previous_version_id": previous_version_id,
                "committed_version_id": new_ver.id,
                "rows_merged": int(len(valid_df)),
                "rows_rejected": batch.rejected_row_count,
            },
        )
    )
    db.flush()
    return commit


def rollback_commit(
    db: Session,
    *,
    org_id: str,
    user_id: str,
    commit_id: str,
) -> dict[str, Any]:
    commit = (
        db.query(HartsExecutionCommit)
        .filter(HartsExecutionCommit.id == commit_id, HartsExecutionCommit.organization_id == org_id)
        .first()
    )
    if not commit:
        raise ValueError("Commit not found for this organization.")
    if not commit.previous_version_id:
        raise ValueError("Commit has no previous version to roll back to.")

    restored = lh.rollback_dataset_version(
        db,
        org_id=org_id,
        dataset_id=commit.dataset_id,
        target_version_id=commit.previous_version_id,
        user_id=user_id,
    )
    commit.status = "rolled_back"
    db.flush()
    return {
        "commit_id": commit.id,
        "status": commit.status,
        "restored_version_id": restored.id,
        "restored_layer": restored.layer,
    }


def resolve_rejected_record(
    db: Session,
    *,
    org_id: str,
    user_id: str,
    record_id: str,
    action: str,
    corrected_payload: dict[str, Any] | None = None,
) -> HartsRejectedRecord:
    rec = (
        db.query(HartsRejectedRecord)
        .filter(HartsRejectedRecord.id == record_id, HartsRejectedRecord.organization_id == org_id)
        .first()
    )
    if not rec:
        raise ValueError("Rejected record not found for this organization.")
    if action == "correct_and_mark_ready" and corrected_payload is not None:
        rec.payload_json = corrected_payload
        rec.processing_attempt += 1
        rec.resolution_status = "corrected_pending_reprocess"
        rec.recoverability_status = "ready_to_reprocess"
    elif action == "dismiss":
        rec.resolution_status = "dismissed"
    elif action == "confirm_reject":
        rec.resolution_status = "permanently_rejected"
        rec.recoverability_status = "non_recoverable"
    else:
        raise ValueError(f"Unsupported action '{action}'.")
    rec.resolved_by = user_id
    db.flush()
    return rec
