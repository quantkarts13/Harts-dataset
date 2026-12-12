"""Independent evaluation endpoints."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query

CODE_DIR = Path(__file__).resolve().parents[2]
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from agent.engine_bridge import get_evaluator_module
from api.database import save_evaluation_snapshot
from api.services.campaign_service import get_evaluation_summary
from evaluation.agent_evaluation import run_batch_agent_evaluation
from ml.predictor import get_ml_metadata


router = APIRouter(prefix="/api", tags=["Independent Evaluation"])


@router.get("/evaluation")
def get_evaluation(
    sample_limit: int = Query(default=15, ge=1, le=50),
    include_verdicts: bool = Query(default=True),
    verdict_limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    data = get_evaluation_summary(run_if_missing=True)
    if not include_verdicts:
        data = {**data, "verdicts": []}
    else:
        data = {**data, "verdicts": (data.get("verdicts") or [])[:verdict_limit]}
    return data


@router.post("/evaluation/run")
def run_evaluation(sample_limit: int = Query(default=15, ge=1, le=50)) -> dict[str, Any]:
    evaluator = get_evaluator_module()
    try:
        evaluator.main()
    except SystemExit:
        pass
    agent_eval = run_batch_agent_evaluation(sample_limit=sample_limit)
    summary_only = get_evaluation_summary(run_if_missing=False)
    snapshot = {
        "summary": summary_only.get("summary", {}),
        "agent_evaluation": agent_eval,
        "ml_validation": get_ml_metadata(),
    }
    save_evaluation_snapshot(snapshot)
    return {
        **snapshot,
        "verdicts": (summary_only.get("verdicts") or [])[:100],
    }

