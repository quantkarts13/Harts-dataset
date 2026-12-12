"""Tool 6: Secondary metric constraint aggregation and threshold analysis."""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field

from ..engine_bridge import get_engine_module
from ..schemas import EvidenceState
from ..tool_registry import RegisteredTool


class SecondaryInput(BaseModel):
    secondary_metric: str | None = Field(default=None)


class SecondaryOutput(BaseModel):
    secondary_metric: str | None
    operator: str | None
    limit_pct: float | None
    passing_pairs: int
    failing_pairs: int
    pending_or_unavailable_pairs: int
    pair_details: list[dict[str, Any]]
    evidence_ids: list[str]
    summary: str


def _handle(
    args: SecondaryInput,
    request: dict[str, Any],
    state: EvidenceState,
    data: dict[str, Any],
) -> dict[str, Any]:
    engine = get_engine_module()
    metric_name = args.secondary_metric or request.get("secondary_metric") or None
    if not state.performance_checked:
        candidates = engine.collect(request, data)
        aggregates = engine.aggregate(candidates, request)
        state.candidates = candidates
        state.aggregates = aggregates
        state.performance_checked = True
    else:
        candidates = state.candidates
        aggregates = state.aggregates

    evidence_ids: list[str] = []
    for c in candidates:
        sec = c["secondary"].get("report")
        if sec and sec.get("report_id"):
            rid = sec["report_id"]
            if rid not in state.seen_source_ids:
                state.seen_source_ids.append(rid)
                state.evidence_refs.append(
                    {
                        "source_id": rid,
                        "detail": f"{sec.get('metric')} count and denominator for {c['delivery_id']}.",
                    }
                )
            evidence_ids.append(rid)

    passing = [a for a in aggregates if a["secondary_status"] == "confirmed" and a["secondary_pass"] is True]
    failing = [a for a in aggregates if a["secondary_status"] == "confirmed" and a["secondary_pass"] is False]
    uncertain = [a for a in aggregates if a["secondary_status"] != "confirmed"]

    details = [
        {
            "ad_id": a["ad_id"],
            "scope_id": a["scope_id"],
            "value_pct": round(a["secondary_value"], 4) if a["secondary_value"] is not None else None,
            "status": a["secondary_status"],
            "meets_limit": a["secondary_pass"],
        }
        for a in aggregates
    ]
    state.secondary_checked = True
    state.secondary_summary = details

    if metric_name and uncertain:
        state.missing_information.append(
            f"{len(uncertain)} ad/scope pair(s) have pending/partial/unavailable {metric_name} reports."
        )

    limit_val = engine.n(request.get("secondary_limit_pct"))
    return {
        "secondary_metric": metric_name,
        "operator": request.get("secondary_operator") if metric_name else None,
        "limit_pct": limit_val,
        "passing_pairs": len(passing),
        "failing_pairs": len(failing),
        "pending_or_unavailable_pairs": len(uncertain),
        "pair_details": details[:10],
        "evidence_ids": list(dict.fromkeys(evidence_ids)),
        "summary": (
            f"Analyzed {metric_name} ({request.get('secondary_operator')} {limit_val}%): "
            f"{len(passing)} passing, {len(failing)} failing, {len(uncertain)} pending/unavailable."
            if metric_name
            else "No secondary metric constraint specified for this request."
        ),
    }


def build_secondary_metrics_tool() -> RegisteredTool:
    return RegisteredTool(
        name="analyze_secondary_metrics",
        description="Aggregate secondary metric numerators/denominators and evaluate the client's guardrail limit.",
        evidence_sources=["dataset/secondary_reports.sqlite"],
        input_model=SecondaryInput,
        output_model=SecondaryOutput,
        handler=_handle,
    )

