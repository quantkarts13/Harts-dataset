"""Tool 7: Follow-up A/B test design, cost, and residual budget feasibility proposal."""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field

from ..engine_bridge import get_engine_module
from ..schemas import EvidenceState
from ..tool_registry import RegisteredTool


class ProposalInput(BaseModel):
    case_id: str | None = Field(default=None)


class ProposalOutput(BaseModel):
    has_proposal: bool
    proposal: dict[str, Any] | None = None
    summary: str
    evidence_ids: list[str] = Field(default_factory=list)


def _handle(
    args: ProposalInput,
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

    allocations, _ = engine.alloc(request, aggregates)
    proposal = engine.proposed_comparison(request, aggregates, allocations)
    state.proposal_checked = True
    state.proposed_comparisons = [proposal] if proposal else []

    if proposal and proposal.get("fits_budget") is False:
        state.missing_information.append(
            f"Proposed A/B test (${proposal.get('estimated_cost_usd'):.2f}) exceeds post-rollout residual "
            f"(${proposal.get('available_for_test_usd'):.2f}; shortfall ${proposal.get('shortfall_usd'):.2f})."
        )

    return {
        "has_proposal": proposal is not None,
        "proposal": proposal,
        "summary": (
            f"Designed proposed A/B test ({', '.join(proposal.get('varied', []))}); "
            + (
                f"cost=${proposal['estimated_cost_usd']:.2f}, available=${proposal['available_for_test_usd']:.2f}, fits_budget={proposal['fits_budget']}."
                if "estimated_cost_usd" in proposal
                else "no explicit test pricing in request."
            )
            if proposal
            else "No single-variable follow-up test slot specified in request."
        ),
        "evidence_ids": [request["case_id"]] if proposal else [],
    }


def build_experiment_proposal_tool() -> RegisteredTool:
    return RegisteredTool(
        name="propose_ab_experiment",
        description="Design an isolated follow-up A/B test and check two-arm cost + fees against post-rollout budget.",
        evidence_sources=["dataset/marketing_requests.csv", "dataset/case_scopes.sqlite"],
        input_model=ProposalInput,
        output_model=ProposalOutput,
        handler=_handle,
    )

