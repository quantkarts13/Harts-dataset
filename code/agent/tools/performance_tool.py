"""Tool 2: Historical delivery and qualifying outcome performance retrieval."""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field

from ..engine_bridge import get_engine_module
from ..schemas import EvidenceState
from ..tool_registry import RegisteredTool


class PerformanceInput(BaseModel):
    case_id: str | None = Field(default=None)
    as_of: str | None = Field(default=None)


class PerformanceOutput(BaseModel):
    candidate_deliveries: int
    aggregate_pairs: int
    confirmed_pairs: int
    pending_or_partial_pairs: int
    unavailable_pairs: int
    top_candidates: list[dict[str, Any]]
    evidence_ids: list[str]
    summary: str


def _handle(
    args: PerformanceInput,
    request: dict[str, Any],
    state: EvidenceState,
    data: dict[str, Any],
) -> dict[str, Any]:
    engine = get_engine_module()
    req_copy = dict(request)
    if args.case_id:
        req_copy["case_id"] = args.case_id
    if args.as_of:
        req_copy["as_of"] = args.as_of

    candidates = engine.collect(req_copy, data)
    aggregates = engine.aggregate(candidates, req_copy)

    state.performance_checked = True
    state.candidates = candidates
    state.aggregates = aggregates

    evidence_ids: list[str] = []
    for c in candidates:
        did = c["delivery_id"]
        if did not in state.seen_source_ids:
            state.seen_source_ids.append(did)
            state.evidence_refs.append(
                {
                    "source_id": did,
                    "detail": (
                        f"Delivery for {c['ad_id']} in {c['scope_id']} on "
                        f"{c['delivery'].get('delivery_date')}; spend ${c['spend']:.2f}."
                    ),
                }
            )
        evidence_ids.append(did)
        prim = c["primary"].get("report")
        if prim and prim.get("report_id"):
            rid = prim["report_id"]
            if rid not in state.seen_source_ids:
                state.seen_source_ids.append(rid)
                state.evidence_refs.append(
                    {
                        "source_id": rid,
                        "detail": f"Qualifying {prim.get('event')} outcome snapshot for {did}.",
                    }
                )
            evidence_ids.append(rid)

    confirmed = [a for a in aggregates if a["primary_status"] == "confirmed"]
    pending = [a for a in aggregates if a["primary_status"] in {"pending", "partial_window"}]
    unavailable = [a for a in aggregates if a["primary_status"] == "unavailable"]

    if pending:
        state.missing_information.append(
            f"{len(pending)} ad/scope pair(s) have pending or partial-window primary outcomes as of {req_copy['as_of']}."
        )
    if not confirmed:
        state.missing_information.append(
            f"No confirmed positive primary outcomes for {req_copy['success_event']} as of {req_copy['as_of']}."
        )

    top_preview = [
        {
            "ad_id": a["ad_id"],
            "scope_id": a["scope_id"],
            "spend_usd": round(a["spend"], 2),
            "outcomes": a["outcomes"],
            "cost_per_outcome": round(a["cost"], 2) if a["cost"] is not None else None,
            "primary_status": a["primary_status"],
        }
        for a in aggregates[:5]
    ]

    return {
        "candidate_deliveries": len(candidates),
        "aggregate_pairs": len(aggregates),
        "confirmed_pairs": len(confirmed),
        "pending_or_partial_pairs": len(pending),
        "unavailable_pairs": len(unavailable),
        "top_candidates": top_preview,
        "evidence_ids": list(dict.fromkeys(evidence_ids)),
        "summary": (
            f"Retrieved {len(candidates)} eligible deliveries across {len(aggregates)} ad/scope pairs "
            f"({len(confirmed)} confirmed, {len(pending)} pending/partial, {len(unavailable)} unavailable)."
        ),
    }


def build_performance_tool() -> RegisteredTool:
    return RegisteredTool(
        name="get_historical_performance",
        description="Retrieve historical campaign deliveries and primary outcome reports within the as_of cutoff.",
        evidence_sources=["dataset/delivery_report.sqlite", "dataset/outcome_reports.sqlite"],
        input_model=PerformanceInput,
        output_model=PerformanceOutput,
        handler=_handle,
    )

