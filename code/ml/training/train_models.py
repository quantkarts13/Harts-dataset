"""Train and temporally validate leakage-free campaign efficiency and anomaly models."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor, IsolationForest, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = ROOT / "dataset"
MODELS_DIR = Path(__file__).resolve().parents[1] / "models"

NUM_FEATURES = [
    "impressions",
    "clicks",
    "interactions",
    "video_starts",
    "spend_usd",
    "ctr",
    "interaction_rate",
    "cpc",
    "has_video",
    "copy_len",
]

CAT_FEATURES = [
    "platform",
    "channel",
    "device",
    "os",
    "country",
    "language",
    "cta",
    "ad_source",
]


def build_feature_frame(raw_df: pd.DataFrame) -> pd.DataFrame:
    df = raw_df.copy()
    for col in ["impressions", "clicks", "interactions", "video_starts", "spend_usd"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)
    df["ctr"] = np.where(df["impressions"] > 0, df["clicks"] / df["impressions"], 0.0)
    df["interaction_rate"] = np.where(df["impressions"] > 0, df["interactions"] / df["impressions"], 0.0)
    df["cpc"] = np.where(df["clicks"] > 0, df["spend_usd"] / df["clicks"], df["spend_usd"])
    df["has_video"] = df["media_path"].fillna("").str.endswith(".mp4").astype(int)
    df["copy_len"] = df["ad_copy"].fillna("").str.len().astype(int)
    for col in CAT_FEATURES:
        df[col] = df[col].fillna("unknown").astype(str)
    return df[NUM_FEATURES + CAT_FEATURES]


def load_training_dataset() -> pd.DataFrame:
    deliveries = pd.read_sql("SELECT * FROM delivery_report", sqlite3.connect(DATA_DIR / "delivery_report.sqlite"))
    scopes = pd.read_sql("SELECT * FROM case_scopes", sqlite3.connect(DATA_DIR / "case_scopes.sqlite"))
    ads = pd.read_sql("SELECT * FROM ads", sqlite3.connect(DATA_DIR / "ads.sqlite"))
    outcomes = pd.read_sql("SELECT * FROM outcome_reports", sqlite3.connect(DATA_DIR / "outcome_reports.sqlite"))
    reqs = pd.read_csv(DATA_DIR / "marketing_requests.csv")

    merged = deliveries.merge(scopes, on="scope_id", how="inner").merge(ads, on="ad_id", how="inner")
    merged = merged.merge(reqs[["case_id", "success_event", "as_of"]], on="case_id", how="inner")

    # Enforce strict as_of cutoff and settled outcome status to avoid leakage
    merged = merged[merged["delivery_date"].astype(str).str[:10] <= merged["as_of"].astype(str).str[:10]].copy()

    out = outcomes[(outcomes["stage"] == "outcome") & outcomes["count"].notna() & (outcomes["count"] >= 0)].copy()
    out = out.sort_values(["reported_on", "report_id"])
    merged = merged.merge(
        out,
        left_on=["delivery_id", "success_event"],
        right_on=["delivery_id", "event"],
        how="inner",
    )
    merged = merged[merged["reported_on"].astype(str).str[:10] <= merged["as_of"].astype(str).str[:10]].copy()
    settled_ok = merged["settles_on"].isna() | (merged["settles_on"].astype(str).str[:10] <= merged["as_of"].astype(str).str[:10])
    merged = merged[settled_ok].copy()
    merged = merged.sort_values(["reported_on", "report_id"]).groupby("delivery_id", as_index=False).last()

    merged = merged[merged["spend_usd"] > 0].copy()
    merged["outcomes_per_dollar"] = merged["count"].astype(float) / merged["spend_usd"].astype(float)
    merged["delivery_date_dt"] = pd.to_datetime(merged["delivery_date"], errors="coerce")
    merged = merged.sort_values(["delivery_date_dt", "delivery_id"]).reset_index(drop=True)
    return merged


def train_and_save() -> dict[str, Any]:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    df = load_training_dataset()
    X_all = build_feature_frame(df)
    y_all = df["outcomes_per_dollar"].values

    split_idx = int(len(df) * 0.75)
    X_train, X_test = X_all.iloc[:split_idx], X_all.iloc[split_idx:]
    y_train, y_test = y_all[:split_idx], y_all[split_idx:]

    median_val = float(np.median(y_train))
    mean_val = float(np.mean(y_train))
    baseline_median_mae = float(mean_absolute_error(y_test, np.full_like(y_test, median_val)))
    baseline_median_rmse = float(root_mean_squared_error(y_test, np.full_like(y_test, median_val)))
    baseline_mean_mae = float(mean_absolute_error(y_test, np.full_like(y_test, mean_val)))
    baseline_mean_rmse = float(root_mean_squared_error(y_test, np.full_like(y_test, mean_val)))

    def make_pre(dense: bool = False) -> ColumnTransformer:
        return ColumnTransformer(
            [
                ("num", StandardScaler(), NUM_FEATURES),
                (
                    "cat",
                    OneHotEncoder(handle_unknown="ignore", sparse_output=not dense),
                    CAT_FEATURES,
                ),
            ]
        )

    candidates = {
        "Ridge": Pipeline([("pre", make_pre(False)), ("model", Ridge(alpha=10.0))]),
        "RandomForestRegressor": Pipeline(
            [
                ("pre", make_pre(False)),
                ("model", RandomForestRegressor(n_estimators=160, max_depth=8, random_state=42, n_jobs=-1)),
            ]
        ),
        "HistGradientBoostingRegressor": Pipeline(
            [
                ("pre", make_pre(True)),
                ("model", HistGradientBoostingRegressor(max_depth=5, random_state=42)),
            ]
        ),
    }

    eval_table: dict[str, dict[str, float]] = {}
    best_name = ""
    best_mae = float("inf")
    best_pipe: Pipeline | None = None

    for name, pipe in candidates.items():
        pipe.fit(X_train, y_train)
        pred = np.clip(pipe.predict(X_test), 0.0, None)
        mae = float(mean_absolute_error(y_test, pred))
        rmse = float(root_mean_squared_error(y_test, pred))
        r2 = float(r2_score(y_test, pred))
        eval_table[name] = {
            "mae": round(mae, 5),
            "rmse": round(rmse, 5),
            "r2": round(r2, 4),
        }
        if mae < best_mae:
            best_mae = mae
            best_name = name
            best_pipe = pipe

    assert best_pipe is not None

    # 5-fold GroupKFold by campaign_id to verify cross-campaign generalization
    gkf = GroupKFold(n_splits=5)
    cv_maes: list[float] = []
    cv_baseline_maes: list[float] = []
    groups = df["campaign_id"].astype(str).values
    for tr_idx, va_idx in gkf.split(X_all, y_all, groups=groups):
        if best_name == "RandomForestRegressor":
            est = RandomForestRegressor(n_estimators=120, max_depth=8, random_state=42, n_jobs=-1)
        elif best_name == "HistGradientBoostingRegressor":
            est = HistGradientBoostingRegressor(max_depth=5, random_state=42)
        else:
            est = Ridge(alpha=10.0)
        cv_pipe = Pipeline(
            [
                ("pre", make_pre(best_name == "HistGradientBoostingRegressor")),
                ("model", est),
            ]
        )
        cv_pipe.fit(X_all.iloc[tr_idx], y_all[tr_idx])
        va_pred = np.clip(cv_pipe.predict(X_all.iloc[va_idx]), 0.0, None)
        cv_maes.append(float(mean_absolute_error(y_all[va_idx], va_pred)))
        cv_baseline_maes.append(
            float(mean_absolute_error(y_all[va_idx], np.full(len(va_idx), np.median(y_all[tr_idx]))))
        )

    # Refit selected model on all settled rows for production advisory inference
    best_pipe.fit(X_all, y_all)
    joblib.dump(best_pipe, MODELS_DIR / "efficiency_model.joblib")

    # Anomaly detector on delivery funnel metrics
    anomaly_features = ["spend_usd", "impressions", "clicks", "interactions", "ctr", "interaction_rate", "cpc"]
    anomaly_pipe = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("iforest", IsolationForest(contamination=0.05, random_state=42)),
        ]
    )
    anomaly_pipe.fit(X_train[anomaly_features])
    train_anom_rate = float(np.mean(anomaly_pipe.predict(X_train[anomaly_features]) == -1))
    test_anom_rate = float(np.mean(anomaly_pipe.predict(X_test[anomaly_features]) == -1))
    anomaly_pipe.fit(X_all[anomaly_features])
    joblib.dump(anomaly_pipe, MODELS_DIR / "anomaly_model.joblib")

    metadata = {
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "dataset_rows": int(len(df)),
        "unique_campaigns": int(df["campaign_id"].nunique()),
        "temporal_split": {
            "train_rows": int(len(X_train)),
            "test_rows": int(len(X_test)),
            "train_max_date": str(df.iloc[split_idx - 1]["delivery_date"]),
            "test_min_date": str(df.iloc[split_idx]["delivery_date"]),
        },
        "target": "outcomes_per_dollar (settled qualifying outcomes / spend_usd)",
        "features": {"numeric": NUM_FEATURES, "categorical": CAT_FEATURES},
        "baselines_temporal_test": {
            "median_predictor": {
                "mae": round(baseline_median_mae, 5),
                "rmse": round(baseline_median_rmse, 5),
            },
            "mean_predictor": {
                "mae": round(baseline_mean_mae, 5),
                "rmse": round(baseline_mean_rmse, 5),
            },
        },
        "models_temporal_test": eval_table,
        "selected_efficiency_model": best_name,
        "beats_baseline_mae": bool(best_mae < baseline_median_mae),
        "group_kfold_campaign_cv": {
            "folds": 5,
            "model_mean_mae": round(float(np.mean(cv_maes)), 5),
            "median_baseline_mean_mae": round(float(np.mean(cv_baseline_maes)), 5),
        },
        "anomaly_detector": {
            "algorithm": "IsolationForest",
            "features": anomaly_features,
            "contamination": 0.05,
            "train_flagged_rate": round(train_anom_rate, 4),
            "temporal_test_flagged_rate": round(test_anom_rate, 4),
        },
        "limitations": [
            "Advisory forecasts only: ML predictions never override deterministic budget, eligibility, secondary limit, or missing-economics constraints.",
            "Trained on synthetic campaign archive deliveries; cross-campaign generalization varies by success_event definition.",
            "Cannot predict missing signed per-outcome dollar contributions for net_value requests.",
        ],
    }

    (MODELS_DIR / "ml_metadata.json").write_text(
        json.dumps(metadata, indent=2),
        encoding="utf-8",
    )
    return metadata


if __name__ == "__main__":
    result = train_and_save()
    print(json.dumps(result, indent=2))
