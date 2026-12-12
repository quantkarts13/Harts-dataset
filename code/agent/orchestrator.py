"""Autonomous Campaign AI Agent Orchestrator."""

from __future__ import annotations

import json
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from .engine_bridge import get_engine_module, load_dataset_cached
from .evidence_manager import EvidenceManager
from .llm_provider import LLMResponseError, resolve_provider
from .planner import InvestigationPlanner
from .schemas import (
    AgentDecisionResult,
    AgentSettingsConfig,
    CampaignAgentRequest,
    InvestigationStep,
)
from .tool_registry import ToolRegistry
from .tools import (
    build_brief_tool,
    build_budget_tool,
    build_creative_tool,
    build_evidence_verification_tool,
    build_experiment_proposal_tool,
    build_experiment_tool,
    build_performance_tool,
    build_secondary_metrics_tool,
)


def build_default_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(build_brief_tool())
    registry.register(build_budget_tool())
    registry.register(build_performance_tool())
    registry.register(build_secondary_metrics_tool())
    registry.register(build_creative_tool())
    registry.register(build_experiment_tool())
    registry.register(build_experiment_proposal_tool())
    registry.register(build_evidence_verification_tool())
    return registry


class CampaignAgentOrchestrator:
    """Coordinates dynamic tool orchestration, deterministic decision enforcement, and independent evaluation."""

    def __init__(
        self,
        settings: AgentSettingsConfig | None = None,
        registry: ToolRegistry | None = None,
        requests: list[dict[str, Any]] | None = None,
        data: dict[str, Any] | None = None,
    ) -> None:
        self.settings = settings or AgentSettingsConfig()
        self.registry = registry or build_default_registry()
        if requests is not None and data is not None:
            self.requests = requests
            self.data = data
        else:
            self.requests, self.data = load_dataset_cached()
        self.requests_by_id = {r["case_id"]: r for r in self.requests}

    def _resolve_request_and_data(
        self,
        req_input: CampaignAgentRequest,
    ) -> tuple[dict[str, Any], dict[str, Any], bool]:
        """Resolve an existing scored case or build a campaign-scoped request view."""
        if req_input.case_id and req_input.case_id in self.requests_by_id:
            base = dict(self.requests_by_id[req_input.case_id])
            # If user didn't pass custom overrides, keep exact scored row
            if req_input.question:
                base["question"] = req_input.question
            if req_input.budget_usd != 100.0 or not base.get("budget_usd"):
                # Keep original budget unless custom non-default or explicitly changed
                pass
            return base, self.data, True

        # Ad-hoc / custom campaign analysis
        campaign_id = req_input.campaign_id
        if not campaign_id:
            # Default to first campaign if omitted
            campaign_id = self.requests[0]["campaign_id"]

        matching_cases = [r for r in self.requests if r["campaign_id"] == campaign_id]
        template = matching_cases[0] if matching_cases else self.requests[0]
        custom_case_id = req_input.case_id or f"custom_{uuid.uuid4().hex[:8]}"

        request_dict = {
            "case_id": custom_case_id,
            "campaign_id": campaign_id,
            "question": req_input.question or template.get("question", ""),
            "as_of": req_input.as_of or template.get("as_of", "2026-12-31"),
            "decision_deadline": req_input.decision_deadline or template.get("decision_deadline", ""),
            "budget_usd": str(req_input.budget_usd),
            "objective": req_input.objective,
            "success_event": req_input.success_event or template.get("success_event", ""),
            "outcome_value_usd": (
                str(req_input.outcome_value_usd)
                if req_input.outcome_value_usd is not None
                else template.get("outcome_value_usd", "")
            ),
            "incentive_cost_usd": (
                str(req_input.incentive_cost_usd)
                if req_input.incentive_cost_usd is not None
                else template.get("incentive_cost_usd", "")
            ),
            "secondary_metric": req_input.secondary_metric or "",
            "secondary_operator": req_input.secondary_operator or "<=",
            "secondary_limit_pct": (
                str(req_input.secondary_limit_pct)
                if req_input.secondary_limit_pct is not None
                else ""
            ),
        }

        # Map existing campaign scopes onto custom_case_id in a shallow copy of scopes_by_case
        campaign_scopes: list[dict[str, Any]] = []
        seen_scope_ids: set[str] = set()
        for case_row in matching_cases:
            for sc in self.data["scopes_by_case"].get(case_row["case_id"], []):
                if sc["scope_id"] not in seen_scope_ids:
                    seen_scope_ids.add(sc["scope_id"])
                    campaign_scopes.append(sc)

        working_data = dict(self.data)
        scopes_copy = dict(self.data["scopes_by_case"])
        scopes_copy[custom_case_id] = campaign_scopes
        working_data["scopes_by_case"] = scopes_copy
        return request_dict, working_data, False

    def _build_alternatives(
        self,
        aggregates: list[dict[str, Any]],
        allocations: list[dict[str, Any]],
        request: dict[str, Any],
    ) -> list[dict[str, Any]]:
        allocated_lookup = {
            (a["scope"]["scope_id"], a["ad_variant_id"]): a["allocation_usd"]
            for a in allocations
        }
        alternatives: list[dict[str, Any]] = []
        for item in aggregates:
            pair = (item["scope_id"], item["ad_id"])
            funded = allocated_lookup.get(pair, 0.0)
            status = "funded" if funded > 0 else "excluded"
            reason = "Selected by objective ranking within all constraints."
            if funded <= 0:
                if item["primary_status"] != "confirmed":
                    reason = f"Primary outcome status is {item['primary_status']}."
                elif item.get("creative_compatibility", {}).get("compatible") is False:
                    reason = "Failed active creative visual compatibility limit."
                elif request.get("secondary_metric") and item["secondary_pass"] is not True:
                    reason = (
                        f"Secondary metric status={item['secondary_status']}, "
                        f"meets_limit={item['secondary_pass']}."
                    )
                else:
                    reason = "Not funded due to budget exhaustion, lower objective rank, or spend/capacity cap."
            alternatives.append(
                {
                    "ad_id": item["ad_id"],
                    "scope_id": item["scope_id"],
                    "status": status,
                    "allocation_usd": funded,
                    "spend_usd": round(item["spend"], 2),
                    "outcomes": item["outcomes"],
                    "cost_per_outcome": round(item["cost"], 2) if item["cost"] is not None else None,
                    "primary_status": item["primary_status"],
                    "secondary_value_pct": round(item["secondary_value"], 3) if item["secondary_value"] is not None else None,
                    "secondary_status": item["secondary_status"],
                    "secondary_pass": item["secondary_pass"],
                    "reason": reason,
                }
            )
        return alternatives

    def _ml_advisory(self, candidates: list[dict[str, Any]], data: dict[str, Any]) -> dict[str, Any]:
        code_dir = str(Path(__file__).resolve().parents[1])
        if code_dir not in sys.path:
            sys.path.insert(0, code_dir)
        try:
            from ml.predictor import predict_candidates_advisory
            return predict_candidates_advisory(candidates, data)
        except Exception as exc:
            return {
                "available": False,
                "advisory_only": True,
                "note": f"ML advisory module unavailable: {exc}",
                "predictions": [],
                "anomalies": [],
            }

    def _inline_evaluate(
        self,
        *,
        result_dict: dict[str, Any],
        request: dict[str, Any],
        working_data: dict[str, Any],
        is_scored_case: bool,
    ) -> dict[str, Any]:
        code_dir = str(Path(__file__).resolve().parents[1])
        if code_dir not in sys.path:
            sys.path.insert(0, code_dir)
        try:
            from evaluation.agent_evaluation import evaluate_agent_decision
            return evaluate_agent_decision(
                result=result_dict,
                request=request,
                data=working_data,
                is_scored_case=is_scored_case,
            )
        except Exception as exc:
            return {"passed": False, "checks": {}, "errors": [f"Evaluator error: {exc}"]}

    def run(
        self,
        req_input: CampaignAgentRequest,
        *,
        run_id: str | None = None,
        settings_override: AgentSettingsConfig | None = None,
    ) -> AgentDecisionResult:
        t0 = time.perf_counter()
        active_settings = (settings_override or self.settings).model_copy()
        if req_input.mode_override:
            active_settings.operating_mode = req_input.mode_override

        rid = run_id or f"run_{uuid.uuid4().hex[:12]}"
        request_dict, working_data, is_scored_case = self._resolve_request_and_data(req_input)
        provider, operating_mode, provider_health = resolve_provider(active_settings)

        evidence_mgr = EvidenceManager(working_data)
        state = evidence_mgr.create_state(request_dict)
        planner = InvestigationPlanner(self.registry, evidence_mgr)

        steps: list[InvestigationStep] = []
        completed_tools: list[str] = []
        seen_signatures: set[str] = set()
        llm_calls = 0
        prompt_tokens = 0
        completion_tokens = 0
        termination_reason = "completed_all_evidence_checks"

        for iteration in range(1, active_settings.max_iterations + 1):
            if len(steps) >= active_settings.max_tool_calls:
                termination_reason = f"max_tool_calls_reached ({active_settings.max_tool_calls})"
                break

            gaps = evidence_mgr.identify_gaps(state, request_dict)
            planned = planner.plan_next(
                request=request_dict,
                state=state,
                gaps=gaps,
                completed_tools=completed_tools,
                seen_signatures=seen_signatures,
                provider=provider,
                operating_mode=operating_mode,
            )
            llm_calls += planned.llm_calls_delta
            prompt_tokens += planned.prompt_tokens_delta
            completion_tokens += planned.completion_tokens_delta

            if planned.action == "terminate" or not planned.tool_name:
                termination_reason = (
                    "evidence_sufficient" if not gaps else "no_further_non_duplicate_tools"
                )
                break

            tool_record = self.registry.execute(
                iteration=iteration,
                tool_name=planned.tool_name,
                raw_arguments=planned.arguments,
                request=request_dict,
                state=state,
                data=working_data,
                seen_signatures=seen_signatures,
            )
            if tool_record.status == "success":
                completed_tools.append(planned.tool_name)

            # Recover gracefully if an error or duplicate occurred
            if tool_record.status in {"error", "skipped_duplicate"}:
                fallback_plan = planner._deterministic_pick(
                    evidence_mgr.identify_gaps(state, request_dict),
                    request_dict,
                    seen_signatures,
                    source="fallback_after_llm_error",
                    note_prefix="Recovered after tool issue: ",
                )
                if fallback_plan.action == "call_tool" and fallback_plan.tool_name:
                    tool_record = self.registry.execute(
                        iteration=iteration,
                        tool_name=fallback_plan.tool_name,
                        raw_arguments=fallback_plan.arguments,
                        request=request_dict,
                        state=state,
                        data=working_data,
                        seen_signatures=seen_signatures,
                    )
                    if tool_record.status == "success":
                        completed_tools.append(fallback_plan.tool_name)
                    planned = fallback_plan

            sufficiency = evidence_mgr.assess_sufficiency(state, request_dict)
            steps.append(
                InvestigationStep(
                    iteration=iteration,
                    gaps_identified=gaps,
                    selected_tool=planned.tool_name,
                    selection_source=planned.selection_source,  # type: ignore[arg-type]
                    concise_reason=planned.concise_reason,
                    tool_record=tool_record,
                    sufficiency_after_step=sufficiency["ready_for_decision"],
                )
            )
            if sufficiency["ready_for_decision"]:
                termination_reason = "evidence_sufficient"
                break
        else:
            termination_reason = f"max_iterations_reached ({active_settings.max_iterations})"

        # Execute trusted deterministic engine (source of truth for all allocations & constraints)
        engine = get_engine_module()
        output_row, _ = engine.process(request_dict, working_data)
        allocations = json.loads(output_row["allocations_json"])
        decision_metrics = json.loads(output_row["decision_metrics_json"])
        creative_recs = json.loads(output_row["creative_recommendations_json"])
        comparisons = json.loads(output_row["comparisons_json"])
        evidence_refs = json.loads(output_row["evidence_refs_json"])
        unallocated = float(output_row["unallocated_budget_usd"])
        rationale_text = output_row["rationale"]

        # Refresh candidates/aggregates from deterministic run for complete metadata
        candidates = engine.collect(request_dict, working_data)
        aggregates = engine.aggregate(candidates, request_dict)
        alternatives = self._build_alternatives(aggregates, allocations, request_dict)
        sufficiency_final = evidence_mgr.assess_sufficiency(state, request_dict)

        recommended_next_action = (
            "Proceed with the funded rollout allocations and monitor settled reporting."
            if allocations
            else (
                "Supply authoritative missing evidence (e.g., signed contribution terms or settled reports) before allocating budget."
            )
        )
        if any(c.get("status") == "proposed" for c in comparisons):
            recommended_next_action += " Review the proposed isolated A/B test feasibility."

        concise_summary = rationale_text
        model_used = active_settings.ollama_model if operating_mode == "local_ai" else None

        if operating_mode == "local_ai":
            try:
                synth = provider.synthesize_summary(
                    request_summary={
                        "case_id": request_dict["case_id"],
                        "campaign_id": request_dict["campaign_id"],
                        "objective": request_dict["objective"],
                        "budget_usd": request_dict["budget_usd"],
                    },
                    decision_payload={
                        "allocations": allocations,
                        "unallocated_budget_usd": unallocated,
                    },
                    evidence_refs=evidence_refs,
                    missing_information=sufficiency_final["missing_information"],
                )
                llm_calls += 1
                prompt_tokens += int(synth.get("prompt_tokens") or 0)
                completion_tokens += int(synth.get("completion_tokens") or 0)
                if synth.get("concise_summary"):
                    concise_summary = synth["concise_summary"]
                if synth.get("recommended_next_action"):
                    recommended_next_action = synth["recommended_next_action"]
            except LLMResponseError:
                pass

        ml_insights = self._ml_advisory(candidates, working_data)
        duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        preliminary_result = AgentDecisionResult(
            run_id=rid,
            case_id=request_dict["case_id"],
            campaign_id=request_dict["campaign_id"],
            status="completed",
            operating_mode=operating_mode,
            provider=provider.provider_name,
            model_used=model_used,
            llm_calls=llm_calls,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            termination_reason=termination_reason,
            iterations=len(steps),
            tool_calls_count=len(steps),
            duration_ms=duration_ms,
            allocations=allocations,
            unallocated_budget_usd=unallocated,
            decision_metrics=decision_metrics,
            creative_recommendations=creative_recs,
            comparisons=comparisons,
            evidence_refs=evidence_refs,
            rationale=rationale_text,
            concise_reasoning_summary=concise_summary,
            alternatives_considered=alternatives,
            missing_information=sufficiency_final["missing_information"],
            evidence_sufficiency=sufficiency_final,
            recommended_next_action=recommended_next_action,
            ml_insights=ml_insights,
            evaluation={},
            steps=steps,
        )

        evaluation = self._inline_evaluate(
            result_dict=preliminary_result.model_dump(),
            request=request_dict,
            working_data=working_data,
            is_scored_case=is_scored_case,
        )
        preliminary_result.evaluation = evaluation
        return preliminary_result
