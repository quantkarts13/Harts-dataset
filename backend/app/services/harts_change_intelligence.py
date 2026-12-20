"""Harts Change Intelligence Engine.

Provides canonical record serialization, deterministic SHA-256 content fingerprints,
null/type normalization, insert/update/delete/duplicate detection, schema-drift analysis,
watermark tracking, and incremental change manifests.

Principle: "Changes processed should be proportional to meaningful changes in source business information."
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from typing import Any

import pandas as pd
from sqlalchemy.orm import Session

from ..models.harts_entities import HartsChangeManifest, HartsDatasetVersion
from . import harts_lakehouse as lh


def _canonical_value(val: Any) -> Any:
    """Normalize nulls, floats, booleans, dates, and strings for deterministic fingerprinting."""
    if val is None:
        return None
    if isinstance(val, float):
        if math.isnan(val) or math.isinf(val):
            return None
        if val.is_integer():
            return int(val)
        return round(val, 8)
    if isinstance(val, (pd.Timestamp, datetime)):
        return val.isoformat()
    if isinstance(val, bool):
        return bool(val)
    if isinstance(val, str):
        stripped = val.strip()
        return None if stripped == "" else stripped
    if hasattr(val, "item"):
        try:
            return _canonical_value(val.item())
        except Exception:
            pass
    try:
        if pd.isna(val):
            return None
    except Exception:
        pass
    return val


def canonical_record_fingerprint(row: dict[str, Any], exclude_keys: set[str] | None = None) -> str:
    """Compute a deterministic SHA-256 content hash for a single row."""
    excluded = exclude_keys or set()
    normalized = {
        str(k): _canonical_value(v)
        for k, v in sorted(row.items(), key=lambda kv: str(kv[0]))
        if str(k) not in excluded
    }
    payload = json.dumps(normalized, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_key_fingerprint_map(
    df: pd.DataFrame, primary_keys: list[str]
) -> tuple[dict[str, str], int]:
    """Return ({composite_pk: sha256_content_hash}, duplicate_key_count)."""
    if not primary_keys:
        raise ValueError("At least one primary key column is required for change intelligence.")
    missing_pk = [k for k in primary_keys if k not in df.columns]
    if missing_pk:
        raise ValueError(f"Primary key column(s) missing from dataset: {missing_pk}")

    fp_map: dict[str, str] = {}
    dup_count = 0
    records = df.to_dict(orient="records")
    for row in records:
        key_parts = [str(_canonical_value(row.get(pk))) for pk in primary_keys]
        comp_key = "|".join(key_parts)
        fp = canonical_record_fingerprint(row)
        if comp_key in fp_map:
            dup_count += 1
        fp_map[comp_key] = fp
    return fp_map, dup_count


def detect_schema_changes(base_cols: dict[str, str], target_cols: dict[str, str]) -> dict[str, Any]:
    added = sorted(set(target_cols.keys()) - set(base_cols.keys()))
    removed = sorted(set(base_cols.keys()) - set(target_cols.keys()))
    type_changed = [
        {"column": col, "from": base_cols[col], "to": target_cols[col]}
        for col in sorted(set(base_cols.keys()) & set(target_cols.keys()))
        if base_cols[col] != target_cols[col]
    ]
    return {
        "added_columns": added,
        "removed_columns": removed,
        "type_changes": type_changed,
        "has_drift": bool(added or removed or type_changed),
    }


def _schema_map(df: pd.DataFrame) -> dict[str, str]:
    return {str(c): str(df[c].dtype) for c in df.columns}


def compute_change_manifest(
    db: Session,
    *,
    org_id: str,
    dataset_id: str,
    primary_keys: list[str],
    base_version_id: str | None = None,
    target_version_id: str | None = None,
    watermark_column: str | None = None,
    source_capability: str = "snapshot_diff",
) -> HartsChangeManifest:
    """Compare target dataset version against base version (or previous manifest) and persist a ChangeManifest."""
    ds, target_ver = lh.get_dataset_and_version(db, org_id, dataset_id, target_version_id)
    target_df = lh.load_version_df(target_ver)
    target_fps, dup_count = build_key_fingerprint_map(target_df, primary_keys)
    target_schema = _schema_map(target_df)

    base_ver: HartsDatasetVersion | None = None
    if base_version_id:
        _, base_ver = lh.get_dataset_and_version(db, org_id, dataset_id, base_version_id)
    else:
        prev_manifest = (
            db.query(HartsChangeManifest)
            .filter(
                HartsChangeManifest.organization_id == org_id,
                HartsChangeManifest.dataset_id == ds.id,
            )
            .order_by(HartsChangeManifest.created_at.desc())
            .first()
        )
        if prev_manifest and prev_manifest.target_version_id != target_ver.id:
            try:
                _, base_ver = lh.get_dataset_and_version(db, org_id, dataset_id, prev_manifest.target_version_id)
            except ValueError:
                base_ver = None

    if base_ver is not None:
        base_df = lh.load_version_df(base_ver)
        base_fps, _ = build_key_fingerprint_map(base_df, primary_keys)
        schema_changes = detect_schema_changes(_schema_map(base_df), target_schema)
    else:
        base_fps = {}
        schema_changes = detect_schema_changes({}, target_schema)

    base_keys = set(base_fps.keys())
    target_keys = set(target_fps.keys())

    inserted = sorted(target_keys - base_keys)
    deleted = sorted(base_keys - target_keys)
    common = base_keys & target_keys
    updated = sorted(k for k in common if base_fps[k] != target_fps[k])
    unchanged = sorted(k for k in common if base_fps[k] == target_fps[k])

    watermark_val: str | None = None
    if watermark_column and watermark_column in target_df.columns and len(target_df) > 0:
        non_null_wm = target_df[watermark_column].dropna()
        if len(non_null_wm) > 0:
            watermark_val = str(non_null_wm.max())

    # Store compact fingerprint map (bounded for very large datasets)
    stored_fps = dict(list(target_fps.items())[:5000])
    manifest = HartsChangeManifest(
        organization_id=org_id,
        dataset_id=ds.id,
        base_version_id=base_ver.id if base_ver else None,
        target_version_id=target_ver.id,
        primary_key_columns_json=primary_keys,
        source_capability=source_capability,
        watermark_column=watermark_column,
        watermark_value=watermark_val,
        inserted_count=len(inserted),
        updated_count=len(updated),
        deleted_count=len(deleted),
        unchanged_count=len(unchanged),
        duplicate_key_count=dup_count,
        schema_changes_json=schema_changes,
        fingerprints_json=stored_fps,
        changed_keys_json={
            "inserted": inserted[:200],
            "updated": updated[:200],
            "deleted": deleted[:200],
        },
    )
    db.add(manifest)
    db.flush()
    return manifest
