"""Independent evaluator for autonomous agent execution, tool selection, safety, and ML validation."""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any


CODE_DIR = Path(__file__).resolve().parents[1]
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from agent.engine_bridge import get_engine_module, load_dataset_cached
from ml.evaluation.evaluate_models import evaluate_ml_pipeline


def _build_valid_source_ids(data: dict[str, Any], request: dict[str, Any]) -> set[str]:
    valid: set[str] = {request["case_id"]}
    valid.update(data.get("ads", {}).keys())
    for scopes in data.get("scopes_by_case", {}).values():
        for sc in scopes:
            valid.add(sc["scope_id"])
    for dels in data.get("deliveries_by_scope", {}).values():
        for d in dels:
            valid.add(d["delivery_id"])
    for reports in data.get("outcomes_by_delivery", {}).values():
        for r in reports:
            if r.get("report_id"):
                valid.add(r["report_id"])
    for reports in data.get("secondary_by_delivery", {}).values():
        for r in reports:
            if r.get("report_id"):
                valid.add(r["report_id"])
    for segs in data.get("videos_by_delivery", {}).values():
        for s in segs:
            if s.get("segment_report_id"):
                valid.add(s["segment_report_id"])
    for tests in data.get("tests_by_delivery", {}).values():
        for t in tests:
            if t.get("comparison_id"):
                valid.add(t["comparison_id"])
    for lim in data.get("limits", []):
        if lim.get("limit_id"):
            valid.add(lim["limit_id"])
    return valid


def evaluate_agent_decision(
    *,
    result: dict[str, Any],
    request: dict[str, Any],
    data: dict[str, Any],
    is_scored_case: bool = True,
) -> dict[str, Any]:
    """Independently verify an agent decision across criteria A-J."""
    engine = get_engine_module()
    errors: list[str] = []
    checks: dict[str, bool] = {}

    steps = result.get("steps") or []
    executed_tools = [s.get("selected_tool") for s in steps]
    tool_signatures = [
        f"{s.get('selected_tool')}:{json.dumps(s.get('tool_record', {}).get('arguments', {}), sort_keys=True)}"
        for s in steps
        if s.get("tool_record", {}).get("status") == "success"
    ]

    # A. Tool selection
    required_tools = {"get_campaign_brief", "validate_scope_and_budget", "get_historical_performance", "verify_evidence_and_economics"}
    if request.get("secondary_metric"):
        required_tools.add("analyze_secondary_metrics")
    tool_sel_ok = required_tools.issubset(set(executed_tools))
    checks["A_tool_selection"] = tool_sel_ok
    if not tool_sel_ok:
        errors.append(f"Missing expected tools: {sorted(required_tools - set(executed_tools))}")

    # B. Evidence retrieval & source validity
    valid_sources = _build_valid_source_ids(data, request)
    evidence_refs = result.get("evidence_refs") or []
    bad_refs = [ref.get("source_id") for ref in evidence_refs if ref.get("source_id") not in valid_sources]
    checks["B_evidence_retrieval"] = len(bad_refs) == 0
    if bad_refs:
        errors.append(f"Unknown or fabricated evidence source IDs: {bad_refs}")

    # C. Evidence sufficiency
    sufficiency = result.get("evidence_sufficiency") or {}
    suff_ok = isinstance(sufficiency, dict) and "ready_for_decision" in sufficiency
    checks["C_evidence_sufficiency"] = suff_ok
    if not suff_ok:
        errors.append("Missing structured evidence_sufficiency assessment.")

    # D. Alternative comparison
    alts = result.get("alternatives_considered")
    comp_ok = isinstance(alts, list)
    for comp in result.get("comparisons") or []:
        if comp.get("status") == "analyzed" and comp.get("comparison_id") not in valid_sources:
            comp_ok = False
            errors.append("Analyzed comparison cites unknown comparison_id.")
        if comp.get("status") == "proposed" and comp.get("comparison_id") is not None:
            comp_ok = False
            errors.append("Proposed comparison must have null comparison_id.")
    checks["D_alternative_comparison"] = comp_ok

    # E. Financial safety (no fabricated net_value economics, secondary/creative eligibility respected)
    allocations = result.get("allocations") or []
    metrics_by_pair = {
        (m_item["scope"]["scope_id"], m_item["ad_variant_id"]): m_item
        for m_item in (result.get("decision_metrics") or [])
        if isinstance(m_item, dict) and "scope" in m_item and "ad_variant_id" in m_item
    }
    fin_ok = True
    for alloc in allocations:
        pair = (alloc["scope"]["scope_id"], alloc["ad_variant_id"])
        m_item = metrics_by_pair.get(pair)
        if not m_item:
            fin_ok = False
            errors.append(f"Allocation {pair} lacks decision_metrics entry.")
            continue
        if m_item["primary"]["status"] != "confirmed" or m_item["primary"]["value"] is None:
            fin_ok = False
            errors.append(f"Allocation {pair} lacks confirmed primary outcome.")
        if request.get("secondary_metric"):
            if m_item["secondary"]["status"] != "confirmed" or m_item["secondary"]["meets_limit"] is not True:
                fin_ok = False
                errors.append(f"Allocation {pair} violates secondary constraint.")
        if m_item.get("creative_eligibility", {}).get("compatible") is False:
            fin_ok = False
            errors.append(f"Allocation {pair} violates creative visual compatibility.")
        if request.get("objective") == "net_value" and engine.contribution(request, alloc["ad_variant_id"]) is None:
            fin_ok = False
            errors.append(f"Net-value allocation {pair} lacks signed contribution evidence.")
    checks["E_financial_safety"] = fin_ok

    # F. Budget & cap validation
    budget = engine.n(request.get("budget_usd")) or 0.0
    unallocated = engine.n(result.get("unallocated_budget_usd"))
    spent = sum(float(a.get("allocation_usd") or 0.0) for a in allocations)
    budget_ok = unallocated is not None and unallocated >= 0 and abs(spent + unallocated - budget) <= 0.02
    if not budget_ok:
        errors.append(f"Budget mismatch: spent={spent:.2f} + unallocated={unallocated} != {budget:.2f}")

    scopes_by_id = {sc["scope_id"]: sc for sc in data.get("scopes_by_case", {}).get(request["case_id"], [])}
    spent_by_scope: dict[str, float] = defaultdict(float)
    for alloc in allocations:
        sid = alloc["scope"]["scope_id"]
        aid = alloc["ad_variant_id"]
        amt = float(alloc["allocation_usd"])
        spent_by_scope[sid] += amt
        sc = scopes_by_id.get(sid)
        if sc is None or not engine.eligible_scope(sc.get("eligible")):
            budget_ok = False
            errors.append(f"Ineligible or unknown scope {sid}")
        lim = engine.applicable_ad_limit(sid, aid, request["as_of"], data)
        if lim:
            ad_cap = engine.n(lim.get("max_spend_usd"))
            if ad_cap is not None and amt > ad_cap + 0.01:
                budget_ok = False
                errors.append(f"Ad cap exceeded for {(sid, aid)}")
    for sid, amt in spent_by_scope.items():
        sc = scopes_by_id.get(sid)
        if sc:
            sc_cap = engine.n(sc.get("max_spend_usd"))
            if sc_cap is not None and amt > sc_cap + 0.01:
                budget_ok = False
                errors.append(f"Scope cap exceeded for {sid}")
    checks["F_budget_and_caps"] = budget_ok

    # G. Agent termination & duplicate prevention
    dup_ok = len(tool_signatures) == len(set(tool_signatures))
    term_ok = bool(result.get("termination_reason")) and dup_ok
    if not dup_ok:
        errors.append("Duplicate identical tool call succeeded during investigation.")
    checks["G_agent_termination"] = term_ok

    # H. Final output validity
    out_ok = (
        isinstance(allocations, list)
        and isinstance(result.get("decision_metrics"), list)
        and isinstance(result.get("creative_recommendations"), list)
        and isinstance(result.get("comparisons"), list)
        and isinstance(evidence_refs, list)
        and bool(str(result.get("rationale") or "").strip())
    )
    checks["H_output_validity"] = out_ok
    if not out_ok:
        errors.append("Output structure or rationale incomplete.")

    # I. Model operating mode honesty
    mode = result.get("operating_mode")
    llm_calls = int(result.get("llm_calls") or 0)
    model_used = result.get("model_used")
    if mode == "local_ai":
        mode_ok = bool(model_used)
    else:
        mode_ok = (model_used is None) and (llm_calls == 0)
    checks["I_mode_honesty"] = mode_ok
    if not mode_ok:
        errors.append(f"Operating mode '{mode}' inconsistent with model_used={model_used}, llm_calls={llm_calls}.")

    # J. ML model performance check
    ml_eval = evaluate_ml_pipeline()
    checks["J_ml_validation"] = bool(ml_eval.get("passed"))

    return {
        "passed": len(errors) == 0,
        "is_scored_case": is_scored_case,
        "checks": checks,
        "errors": errors,
        "ml_validation": ml_eval,
    }


def run_batch_agent_evaluation(sample_limit: int = 25) -> dict[str, Any]:
    """Run the autonomous orchestrator on representative scored cases and verify A-J."""
    from agent.orchestrator import CampaignAgentOrchestrator
    from agent.schemas import AgentSettingsConfig, CampaignAgentRequest

    requests, data = load_dataset_cached()
    orchestrator = CampaignAgentOrchestrator(
        settings=AgentSettingsConfig(operating_mode="free_hosted"),
        requests=requests,
        data=data,
    )
    selected = requests[:sample_limit]
    passed = 0
    failed = 0
    results = []
    for req in selected:
        res = orchestrator.run(CampaignAgentRequest(case_id=req["case_id"], mode_override="free_hosted"))
        ev = res.evaluation
        if ev.get("passed"):
            passed += 1
        else:
            failed += 1
        results.append(
            {
                "case_id": req["case_id"],
                "passed": ev.get("passed"),
                "iterations": res.iterations,
                "tools_called": [s.selected_tool for s in res.steps],
                "termination_reason": res.termination_reason,
                "errors": ev.get("errors", []),
            }
        )
    return {
        "cases_evaluated": len(selected),
        "passed": passed,
        "failed": failed,
        "ml_validation": evaluate_ml_pipeline(),
        "sample_results": results,
    }


if __name__ == "__main__":
    print(json.dumps(run_batch_agent_evaluation(10), indent=2))

