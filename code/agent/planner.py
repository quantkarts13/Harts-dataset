"""Gap-driven autonomous investigation planner with Ollama + deterministic fallback."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .evidence_manager import EvidenceManager
from .llm_provider import BaseLLMProvider, LLMResponseError
from .schemas import EvidenceState, ResolvedMode
from .tool_registry import ToolRegistry


GAP_TO_TOOL: dict[str, tuple[str, str]] = {
    "missing_campaign_brief": (
        "get_campaign_brief",
        "Objective and campaign brief context have not been retrieved yet.",
    ),
    "missing_scope_and_budget": (
        "validate_scope_and_budget",
        "Eligible scopes, spend caps, and date-applicable ad limits need validation.",
    ),
    "missing_performance_evidence": (
        "get_historical_performance",
        "Historical delivery and qualifying outcome evidence within as_of is missing.",
    ),
    "missing_secondary_metric_analysis": (
        "analyze_secondary_metrics",
        "Client specified a secondary guardrail metric that has not been aggregated yet.",
    ),
    "missing_creative_inspection": (
        "inspect_creatives",
        "Creative metadata, visual tone limits, or video segments have not been inspected.",
    ),
    "missing_ab_experiment_check": (
        "get_ab_experiments",
        "A/B comparison evidence exists or is referenced and must be inspected.",
    ),
    "missing_experiment_proposal_check": (
        "propose_ab_experiment",
        "Request asks about a test or comparison slot requiring feasibility analysis.",
    ),
    "missing_evidence_verification": (
        "verify_evidence_and_economics",
        "Final signed economics and constraint verification is required before allocation.",
    ),
}


@dataclass
class PlannedAction:
    action: str  # "call_tool" or "terminate"
    tool_name: str | None
    arguments: dict[str, Any]
    selection_source: str  # "ollama_llm" | "deterministic_planner" | "fallback_after_llm_error"
    concise_reason: str
    llm_calls_delta: int = 0
    prompt_tokens_delta: int = 0
    completion_tokens_delta: int = 0


class InvestigationPlanner:
    """Selects the next investigation step based on active evidence gaps."""

    def __init__(self, registry: ToolRegistry, evidence_manager: EvidenceManager) -> None:
        self.registry = registry
        self.evidence_manager = evidence_manager

    def _default_args(self, tool_name: str, request: dict[str, Any]) -> dict[str, Any]:
        if tool_name in {"get_campaign_brief", "inspect_creatives"}:
            return {"campaign_id": request["campaign_id"]}
        if tool_name == "get_historical_performance":
            return {"case_id": request["case_id"], "as_of": request["as_of"]}
        if tool_name == "analyze_secondary_metrics":
            return {"secondary_metric": request.get("secondary_metric") or None}
        return {"case_id": request["case_id"]}

    def _deterministic_pick(
        self,
        gaps: list[str],
        request: dict[str, Any],
        seen_signatures: set[str],
        source: str = "deterministic_planner",
        note_prefix: str = "",
    ) -> PlannedAction:
        for gap in gaps:
            tool_name, reason = GAP_TO_TOOL.get(gap, (None, ""))
            if not tool_name or self.registry.get(tool_name) is None:
                continue
            args = self._default_args(tool_name, request)
            sig = self.registry.signature(tool_name, args)
            if sig not in seen_signatures:
                return PlannedAction(
                    action="call_tool",
                    tool_name=tool_name,
                    arguments=args,
                    selection_source=source,
                    concise_reason=f"{note_prefix}{reason}".strip(),
                )
        return PlannedAction(
            action="terminate",
            tool_name=None,
            arguments={},
            selection_source=source,
            concise_reason="All relevant evidence gaps resolved or attempted.",
        )

    def plan_next(
        self,
        *,
        request: dict[str, Any],
        state: EvidenceState,
        gaps: list[str],
        completed_tools: list[str],
        seen_signatures: set[str],
        provider: BaseLLMProvider,
        operating_mode: ResolvedMode,
    ) -> PlannedAction:
        if not gaps:
            return PlannedAction(
                action="terminate",
                tool_name=None,
                arguments={},
                selection_source="deterministic_planner"
                if operating_mode != "local_ai"
                else "ollama_llm",
                concise_reason="Evidence sufficiency check passed with zero remaining gaps.",
            )

        if operating_mode != "local_ai":
            return self._deterministic_pick(gaps, request, seen_signatures)

        # In local_ai mode, allow Ollama to dynamically select the next tool
        request_summary = {
            "case_id": request["case_id"],
            "campaign_id": request["campaign_id"],
            "objective": request["objective"],
            "success_event": request["success_event"],
            "budget_usd": request["budget_usd"],
            "as_of": request["as_of"],
            "secondary_metric": request.get("secondary_metric") or None,
            "question": (request.get("question") or "")[:360],
        }
        try:
            llm_choice = provider.select_next_tool(
                request_summary=request_summary,
                gaps=gaps,
                tools=self.registry.list_definitions(),
                completed_tools=completed_tools,
                evidence_snapshot=self.evidence_manager.snapshot(state),
            )
            p_tok = int(llm_choice.get("prompt_tokens") or 0)
            c_tok = int(llm_choice.get("completion_tokens") or 0)
            chosen_tool = llm_choice.get("tool_name")
            reason = str(llm_choice.get("reason") or "Selected by Ollama planner.")

            if chosen_tool and self.registry.get(chosen_tool) is not None:
                args = llm_choice.get("arguments") or self._default_args(chosen_tool, request)
                # Ensure required identifiers default cleanly if omitted by lightweight model
                default_args = self._default_args(chosen_tool, request)
                merged_args = {**default_args, **{k: v for k, v in args.items() if v is not None}}
                sig = self.registry.signature(chosen_tool, merged_args)
                if sig not in seen_signatures:
                    return PlannedAction(
                        action="call_tool",
                        tool_name=chosen_tool,
                        arguments=merged_args,
                        selection_source="ollama_llm",
                        concise_reason=reason,
                        llm_calls_delta=1,
                        prompt_tokens_delta=p_tok,
                        completion_tokens_delta=c_tok,
                    )

            # Recover deterministically if LLM terminated early or duplicated a call
            recovered = self._deterministic_pick(
                gaps,
                request,
                seen_signatures,
                source="fallback_after_llm_error",
                note_prefix="Recovered from redundant/invalid LLM tool choice: ",
            )
            recovered.llm_calls_delta = 1
            recovered.prompt_tokens_delta = p_tok
            recovered.completion_tokens_delta = c_tok
            return recovered
        except LLMResponseError as exc:
            return self._deterministic_pick(
                gaps,
                request,
                seen_signatures,
                source="fallback_after_llm_error",
                note_prefix=f"Ollama planning error ({exc}); deterministic gap fallback: ",
            )

