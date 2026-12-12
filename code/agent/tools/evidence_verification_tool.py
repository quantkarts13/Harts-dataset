"""Tool 8: Signed economics verification, constraint audit, and deterministic engine execution."""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field

from ..engine_bridge import get_engine_module
from ..schemas import EvidenceState
from ..tool_registry import RegisteredTool


class VerificationInput(BaseModel):
    case_id: str | None = Field(default=None)


class VerificationOutput(BaseModel):
    objective: str
    signed_economics_available: bool
    allocations_count: int
    allocated_usd: float
    unallocated_budget_usd: float
    missing_information: list[str]
    evidence_ids: list[str]
    summary: str


def _handle(
    args: VerificationInput,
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
        aggregates = state.aggregates

    signed_ok = True
    if request.get("objective") == "net_value":
        confirmed = [
            a for a in aggregates
            if a["primary_status"] == "confirmed" and (a["outcomes"] or 0) > 0
        ]
        if confirmed and not any(engine.contribution(request, a["ad_id"]) is not None for a in confirmed):
            signed_ok = False
            msg = (
                "Signed per-outcome contribution values are missing for net_value; "
                "no values inferred and budget kept unallocated."
            )
            if msg not in state.missing_information:
                state.missing_information.append(msg)

    allocations, remaining = engine.alloc(request, aggregates)
    allocated_usd = round(sum(float(item["allocation_usd"]) for item in allocations), 2)
    state.economics_verified = True

    return {
        "objective": request.get("objective", ""),
        "signed_economics_available": signed_ok,
        "allocations_count": len(allocations),
        "allocated_usd": allocated_usd,
        "unallocated_budget_usd": float(remaining),
        "missing_information": list(dict.fromkeys(state.missing_information)),
        "evidence_ids": [request["case_id"]],
        "summary": (
            f"Verified constraints and economics ({request.get('objective')}): "
            f"{len(allocations)} placement(s) funded (${allocated_usd:.2f}), "
            f"${float(remaining):.2f} unallocated."
        ),
    }


def build_evidence_verification_tool() -> RegisteredTool:
    return RegisteredTool(
        name="verify_evidence_and_economics",
        description="Verify signed contribution terms, constraint compliance, and deterministic budget feasibility before finalizing.",
        evidence_sources=["dataset/marketing_requests.csv", "code/main.py"],
        input_model=VerificationInput,
        output_model=VerificationOutput,
        handler=_handle,
    )

