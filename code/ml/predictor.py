"""ML advisory inference utilities (never overrides deterministic constraints)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

from .training.train_models import build_feature_frame


MODELS_DIR = Path(__file__).resolve().parent / "models"


@lru_cache(maxsize=1)
def load_ml_artifacts() -> tuple[Any | None, Any | None, dict[str, Any] | None]:
    eff_path = MODELS_DIR / "efficiency_model.joblib"
    anom_path = MODELS_DIR / "anomaly_model.joblib"
    meta_path = MODELS_DIR / "ml_metadata.json"
    if not (eff_path.exists() and anom_path.exists() and meta_path.exists()):
        return None, None, None
    return (
        joblib.load(eff_path),
        joblib.load(anom_path),
        json.loads(meta_path.read_text(encoding="utf-8")),
    )


def get_ml_metadata() -> dict[str, Any]:
    _, _, meta = load_ml_artifacts()
    if meta is None:
        return {"available": False, "note": "ML artifacts not trained yet."}
    return {"available": True, **meta}


def predict_candidates_advisory(
    candidates: list[dict[str, Any]],
    data: dict[str, Any],
) -> dict[str, Any]:
    eff_model, anom_model, meta = load_ml_artifacts()
    if eff_model is None or anom_model is None or meta is None:
        return {
            "available": False,
            "advisory_only": True,
            "note": "ML artifacts not trained yet; run code/ml/training/train_models.py.",
            "predictions": [],
            "anomalies": [],
        }

    if not candidates:
        return {
            "available": True,
            "advisory_only": True,
            "selected_model": meta.get("selected_efficiency_model"),
            "predictions": [],
            "anomalies": [],
        }

    rows = []
    for c in candidates:
        d = c["delivery"]
        s = c["scope"]
        a = c["ad"]
        rows.append(
            {
                "delivery_id": c["delivery_id"],
                "ad_id": c["ad_id"],
                "scope_id": c["scope_id"],
                "impressions": d.get("impressions") or 0,
                "clicks": d.get("clicks") or 0,
                "interactions": d.get("interactions") or 0,
                "video_starts": d.get("video_starts") or 0,
                "spend_usd": d.get("spend_usd") or 0,
                "media_path": a.get("media_path") or "",
                "ad_copy": a.get("ad_copy") or "",
                "platform": s.get("platform") or "unknown",
                "channel": s.get("channel") or "unknown",
                "device": s.get("device") or "unknown",
                "os": s.get("os") or "unknown",
                "country": s.get("country") or "unknown",
                "language": s.get("language") or "unknown",
                "cta": a.get("cta") or "unknown",
                "ad_source": a.get("ad_source") or "campaign",
            }
        )

    raw_df = pd.DataFrame(rows)
    feat_df = build_feature_frame(raw_df)
    pred_eff = eff_model.predict(feat_df)
    anom_features = meta["anomaly_detector"]["features"]
    anom_flags = anom_model.predict(feat_df[anom_features])
    anom_scores = anom_model.decision_function(feat_df[anom_features])

    predictions = []
    anomalies = []
    for idx, row in enumerate(rows):
        eff = max(0.0, float(pred_eff[idx]))
        is_anom = bool(anom_flags[idx] == -1)
        item = {
            "delivery_id": row["delivery_id"],
            "ad_id": row["ad_id"],
            "scope_id": row["scope_id"],
            "status": "projected",
            "advisory_only": True,
            "predicted_outcomes_per_dollar": round(eff, 4),
            "predicted_cost_per_outcome_usd": round(1.0 / eff, 2) if eff > 0.001 else None,
            "anomaly_flag": is_anom,
            "anomaly_score": round(float(anom_scores[idx]), 4),
        }
        predictions.append(item)
        if is_anom:
            anomalies.append(item)

    return {
        "available": True,
        "advisory_only": True,
        "selected_model": meta.get("selected_efficiency_model"),
        "temporal_test_metrics": meta.get("models_temporal_test", {}).get(
            meta.get("selected_efficiency_model", ""), {}
        ),
        "predictions": predictions,
        "anomalies": anomalies,
    }

