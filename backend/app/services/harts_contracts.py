"""Harts Business Data Contract Engine.

Evaluates explicit, versioned business rules separately from statistical anomaly detection.
Supported rule types:
- required: column must not be null/empty
- unique: column values must be unique
- allowed_values: value must be in a specified list
- numeric_range: numeric column must be within [min, max]
- cross_column_gte: col_a >= col_b
- variation_threshold: alert/review when aggregate metric shifts by >= threshold_pct vs baseline
"""

from __future__ import annotations

from typing import Any

import pandas as pd
from sqlalchemy.orm import Session

from ..models.harts_entities import HartsDataContract
from . import harts_lakehouse as lh


def create_data_contract(
    db: Session,
    *,
    org_id: str,
    user_id: str,
    dataset_id: str,
    name: str,
    primary_key_columns: list[str],
    rules: list[dict[str, Any]],
    thresholds: dict[str, Any] | None = None,
    freshness_max_hours: int | None = None,
    min_quality_score: float | None = None,
) -> HartsDataContract:
    # Verify dataset belongs to tenant
    lh.get_dataset_and_version(db, org_id, dataset_id)
    prev_count = (
        db.query(HartsDataContract)
        .filter(HartsDataContract.organization_id == org_id, HartsDataContract.dataset_id == dataset_id)
        .count()
    )
    contract = HartsDataContract(
        organization_id=org_id,
        dataset_id=dataset_id,
        name=name.strip(),
        version=prev_count + 1,
        primary_key_columns_json=primary_key_columns,
        rules_json=rules,
        thresholds_json=thresholds or {},
        freshness_max_hours=freshness_max_hours,
        min_quality_score=min_quality_score,
        status="active",
        created_by=user_id,
    )
    db.add(contract)
    db.flush()
    return contract


def evaluate_contract_on_df(
    df: pd.DataFrame,
    contract: HartsDataContract,
    *,
    baseline_metrics: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Validate every row against business contract rules.

    Returns valid_df, rejected_entries (row-level provenance), rule_summary, and business_warnings.
    Statistical anomalies (e.g., 30% revenue drop) generate business_warnings requiring review,
    NOT automatic deletion or invalidity.
    """
    rejected_by_idx: dict[int, list[dict[str, str]]] = {}
    rule_summary: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    def _flag(idx: int, rule_name: str, reason: str) -> None:
        rejected_by_idx.setdefault(int(idx), []).append({"rule": rule_name, "reason": reason})

    for rule in contract.rules_json or []:
        rtype = str(rule.get("type", "")).lower()
        col = rule.get("column")
        rule_name = rule.get("name") or f"{rtype}:{col or rule.get('col_a', 'rule')}"
        failures = 0

        if rtype == "required" and col:
            if col not in df.columns:
                failures = len(df)
                for idx in df.index:
                    _flag(idx, rule_name, f"Required column '{col}' is missing from dataset.")
            else:
                bad = df[df[col].isna() | (df[col].astype(str).str.strip() == "")]
                failures = len(bad)
                for idx in bad.index:
                    _flag(idx, rule_name, f"Required column '{col}' is null or empty.")

        elif rtype == "unique" and col and col in df.columns:
            dup_mask = df[col].duplicated(keep="first") & df[col].notna()
            bad = df[dup_mask]
            failures = len(bad)
            for idx in bad.index:
                _flag(idx, rule_name, f"Duplicate value '{df.at[idx, col]}' violates uniqueness on '{col}'.")

        elif rtype == "allowed_values" and col and col in df.columns:
            allowed = {str(v) for v in rule.get("values", [])}
            non_null = df[df[col].notna()]
            bad = non_null[~non_null[col].astype(str).isin(allowed)]
            failures = len(bad)
            for idx in bad.index:
                _flag(idx, rule_name, f"Value '{df.at[idx, col]}' not in allowed set {sorted(allowed)}.")

        elif rtype == "numeric_range" and col and col in df.columns:
            num = pd.to_numeric(df[col], errors="coerce")
            mn = rule.get("min")
            mx = rule.get("max")
            for idx in df.index:
                v = num.at[idx]
                if pd.isna(v):
                    if df.at[idx, col] is not None and str(df.at[idx, col]).strip() != "":
                        failures += 1
                        _flag(idx, rule_name, f"Non-numeric value '{df.at[idx, col]}' in numeric column '{col}'.")
                    continue
                if mn is not None and v < float(mn):
                    failures += 1
                    _flag(idx, rule_name, f"Value {v} in '{col}' is below minimum {mn}.")
                elif mx is not None and v > float(mx):
                    failures += 1
                    _flag(idx, rule_name, f"Value {v} in '{col}' exceeds maximum {mx}.")

        elif rtype == "cross_column_gte":
            col_a = rule.get("col_a")
            col_b = rule.get("col_b")
            if col_a in df.columns and col_b in df.columns:
                a = pd.to_numeric(df[col_a], errors="coerce")
                b = pd.to_numeric(df[col_b], errors="coerce")
                bad_mask = a.notna() & b.notna() & (a < b)
                for idx in df[bad_mask].index:
                    failures += 1
                    _flag(idx, rule_name, f"'{col_a}' ({a.at[idx]}) must be >= '{col_b}' ({b.at[idx]}).")

        elif rtype == "variation_threshold" and col and col in df.columns:
            threshold_pct = float(rule.get("threshold_pct", 15.0))
            baseline = (baseline_metrics or {}).get(col)
            if baseline is None and rule.get("baseline") is not None:
                baseline = float(rule["baseline"])
            if baseline and baseline != 0:
                current_total = float(pd.to_numeric(df[col], errors="coerce").dropna().sum())
                pct_change = round(((current_total - baseline) / abs(baseline)) * 100.0, 2)
                if abs(pct_change) >= threshold_pct:
                    warnings.append(
                        {
                            "rule": rule_name,
                            "column": col,
                            "baseline": baseline,
                            "current": round(current_total, 2),
                            "pct_change": pct_change,
                            "threshold_pct": threshold_pct,
                            "review_required": True,
                            "message": (
                                f"Business metric '{col}' shifted {pct_change}% vs baseline {baseline} "
                                f"(exceeds {threshold_pct}% threshold). Mandatory review required; records NOT marked invalid."
                            ),
                        }
                    )

        rule_summary.append({"rule": rule_name, "type": rtype, "failed_rows": failures})

    # Enforce uniqueness on contract primary keys if declared
    pk_cols = contract.primary_key_columns_json or []
    if pk_cols and all(c in df.columns for c in pk_cols):
        pk_dup_mask = df.duplicated(subset=pk_cols, keep="first")
        for idx in df[pk_dup_mask].index:
            _flag(idx, f"primary_key:{','.join(pk_cols)}", f"Duplicate composite primary key {pk_cols}.")

    rejected_indices = sorted(rejected_by_idx.keys())
    valid_df = df.drop(index=rejected_indices).reset_index(drop=True) if rejected_indices else df.copy()
    rejected_entries = []
    for idx in rejected_indices:
        row_dict = df.loc[idx].to_dict()
        pk_val = (
            "|".join(str(row_dict.get(c, idx)) for c in pk_cols)
            if pk_cols and all(c in df.columns for c in pk_cols)
            else f"row:{idx}"
        )
        first_fail = rejected_by_idx[idx][0]
        rejected_entries.append(
            {
                "row_index": int(idx),
                "record_identifier": pk_val,
                "failed_rule": first_fail["rule"],
                "rejection_reason": "; ".join(f["reason"] for f in rejected_by_idx[idx]),
                "payload": {str(k): (None if pd.isna(v) else (v.item() if hasattr(v, "item") else v)) for k, v in row_dict.items()},
            }
        )

    return {
        "valid_df": valid_df,
        "rejected_entries": rejected_entries,
        "rule_summary": rule_summary,
        "warnings": warnings,
        "valid_count": int(len(valid_df)),
        "rejected_count": len(rejected_entries),
    }
