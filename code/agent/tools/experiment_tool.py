"""Tool 4: A/B experiment evidence retrieval within as_of cutoff."""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field

from ..engine_bridge import get_engine_module
from ..schemas import EvidenceState
from ..tool_registry import RegisteredTool


class ExperimentInput(BaseModel):
    case_id: str | None = Field(default=None)


class ExperimentOutput(BaseModel):
    analyzed_count: int
    analyzed_comparisons: list[dict[str, Any]]
    pending_or_incomplete_count: int
    evidence_ids: list[str]
    summary: str


def _handle(
    args: ExperimentInput,
    request: dict[str, Any],
    state: EvidenceState,
    data: dict[str, Any],
) -> dict[str, Any]:
    engine = get_engine_module()
    if not state.performance_checked:
        candidates = engine.collect(request, data)
        aggregates = engine.aggregate(candidates, request)
        state.candidates = candidates
        state.aggregates = aggregates
        state.performance_checked = True
    else:
        candidates = state.candidates
        aggregates = state.aggregates

    # Reuse engine's comparison analyzer without generating proposal here (proposal tool handles proposals)
    all_comps = engine.comparisons(request, candidates, data, aggregates, [])
    analyzed = [c for c in all_comps if c.get("status") == "analyzed"]

    pending_notes: list[dict[str, Any]] = []
    evidence_ids: list[str] = []
    for comp in analyzed:
        cid = comp.get("comparison_id")
        if cid:
            if cid not in state.seen_source_ids:
                state.seen_source_ids.append(cid)
                state.evidence_refs.append(
                    {
                        "source_id": cid,
                        "detail": "Recorded A/B comparison design and arm assignment.",
                    }
                )
            evidence_ids.append(cid)
        if "pending/unavailable" in (comp.get("finding") or "").lower():
            pending_notes.append({"comparison_id": cid, "note": "Arm outcomes or secondary counts are still pending/unavailable."})

    state.experiments_checked = True
    state.analyzed_comparisons = analyzed
    state.pending_comparisons = pending_notes
    if pending_notes:
        state.missing_information.append(
            f"{len(pending_notes)} A/B comparison(s) have pending/unavailable arm metrics by {request['as_of']}."
        )

    return {
        "analyzed_count": len(analyzed),
        "analyzed_comparisons": analyzed,
        "pending_or_incomplete_count": len(pending_notes),
        "evidence_ids": list(dict.fromkeys(evidence_ids)),
        "summary": (
            f"Retrieved {len(analyzed)} A/B comparison(s) reported by {request['as_of']} "
            f"({len(pending_notes)} with pending arm outcomes)."
        ),
    }


def build_experiment_tool() -> RegisteredTool:
    return RegisteredTool(
        name="get_ab_experiments",
        description="Retrieve A/B test comparisons reported by as_of and evaluate arm outcomes without treating pending arms as settled.",
        evidence_sources=["dataset/ab_tests.sqlite"],
        input_model=ExperimentInput,
        output_model=ExperimentOutput,
        handler=_handle,
    )

