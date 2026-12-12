"""Evaluate trained ML artifacts and verify performance against baseline."""

from __future__ import annotations

import json
from pathlib import Path

from ..predictor import get_ml_metadata


def evaluate_ml_pipeline() -> dict:
    meta = get_ml_metadata()
    if not meta.get("available"):
        return {"passed": False, "reason": "Trained ML artifacts missing."}

    selected = meta.get("selected_efficiency_model", "")
    model_mae = meta.get("models_temporal_test", {}).get(selected, {}).get("mae")
    base_mae = meta.get("baselines_temporal_test", {}).get("median_predictor", {}).get("mae")
    passed = bool(model_mae is not None and base_mae is not None and model_mae < base_mae)
    return {
        "passed": passed,
        "selected_model": selected,
        "temporal_test_mae": model_mae,
        "baseline_median_mae": base_mae,
        "group_kfold": meta.get("group_kfold_campaign_cv"),
        "anomaly_detector": meta.get("anomaly_detector"),
    }


if __name__ == "__main__":
    print(json.dumps(evaluate_ml_pipeline(), indent=2))

