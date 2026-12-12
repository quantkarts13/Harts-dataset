"""H&R AI Assistant: NLU, clarification detection, deterministic engine execution, and approval creation."""

from __future__ import annotations

import re
import sys
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..core.config import COMPETITION_CODE_DIR, settings
from ..models.entities import (
    ABExperiment,
    AdVariant,
    AgentTask,
    ApprovalRequest,
    Campaign,
    CampaignScope,
    CreativeAsset,
    EvidenceRecord,
    Organization,
)


def detect_intent_and_gaps(
    *,
    message: str,
    campaign: Campaign | None,
    org: Organization,
    org_campaigns: list[Campaign],
    explicit_params: dict[str, Any],
) -> dict[str, Any]:
    """Analyze user message + org/campaign context and ask only for genuinely missing details."""
    text = message.strip().lower()

    if any(k in text for k in ["experiment", "a/b", "ab test", "compare"]):
        task_type = "experiment_or_comparison"
    elif any(k in text for k in ["creative", "image", "video", "copy", "asset"]):
        task_type = "creative_analysis"
    elif any(k in text for k in ["strategy", "new campaign", "launch", "plan"]):
        task_type = "campaign_strategy"
    elif any(k in text for k in ["report", "export", "summary"]):
        task_type = "report_generation"
    elif any(k in text for k in ["poor", "underperform", "worst", "failing"]):
        task_type = "underperformer_audit"
    elif any(k in text for k in ["budget", "allocate", "optimize", "spend"]):
        task_type = "budget_optimization"
    else:
        task_type = "campaign_analysis"

    # Extract budget mentioned in natural language if not in explicit_params
    budget = explicit_params.get("budget_usd")
    if budget is None:
        m = re.search(r"\$\s*(\d+(?:\.\d{1,2})?)", message)
        if m:
            budget = float(m.group(1))
        elif campaign and campaign.budget_usd > 0:
            budget = campaign.budget_usd

    objective = explicit_params.get("objective") or (campaign.objective if campaign else None)
    if not objective:
        if "net" in text or "profit" in text or "value" in text:
            objective = "net_value"
        elif "max" in text or "volume" in text or "outcome" in text:
            objective = "max_confirmed_outcomes"
        elif "cost" in text or "cpa" in text or "cheaper" in text:
            objective = "cost_per_outcome"

    questions: list[dict[str, Any]] = []

    if campaign is None and task_type != "campaign_strategy":
        if len(org_campaigns) == 1:
            campaign = org_campaigns[0]
            if budget is None and campaign.budget_usd > 0:
                budget = campaign.budget_usd
            if objective is None:
                objective = campaign.objective
        else:
            questions.append({
                "field": "campaign_id",
                "question": "Which campaign in your organization should I analyze or optimize?",
                "options": [{"id": c.id, "label": f"{c.name} (${c.budget_usd:.0f})"} for c in org_campaigns[:8]],
            })

    if task_type == "budget_optimization" and (budget is None or float(budget) <= 0):
        questions.append({
            "field": "budget_usd",
            "question": "What is the total available budget (USD) to allocate?",
        })

    if task_type in {"budget_optimization", "campaign_strategy"} and not objective:
        questions.append({
            "field": "objective",
            "question": "What is your primary optimization objective (cost_per_outcome, max_confirmed_outcomes, or net_value)?",
        })

    if task_type == "campaign_strategy" and not (org.products_services or explicit_params.get("product_description")):
        questions.append({
            "field": "product_description",
            "question": "What product or service is this new campaign promoting, and who is the target market?",
        })

    return {
        "task_type": task_type,
        "resolved_campaign": campaign,
        "budget_usd": budget,
        "objective": objective or (campaign.objective if campaign else "cost_per_outcome"),
        "needs_clarification": len(questions) > 0,
        "clarification_questions": questions,
        "interpreted_objective": (
            f"{task_type.replace('_', ' ').title()} for "
            f"{campaign.name if campaign else org.name} "
            f"({objective or 'cost_per_outcome'})"
        ),
    }


def execute_agent_task(
    db: Session,
    *,
    task: AgentTask,
    campaign: Campaign | None,
    org: Organization,
) -> dict[str, Any]:
    """Run the preserved deterministic engine + dynamic tool orchestration and store traceable results."""
    if str(COMPETITION_CODE_DIR) not in sys.path:
        sys.path.insert(0, str(COMPETITION_CODE_DIR))

    from agent.orchestrator import CampaignAgentOrchestrator
    from agent.schemas import AgentSettingsConfig, CampaignAgentRequest

    task.status = "running"
    db.flush()

    mode_setting = "free_hosted" if settings.HOSTED_MODE else "auto"
    agent_settings = AgentSettingsConfig(
        ollama_base_url=settings.OLLAMA_BASE_URL,
        ollama_model=settings.OLLAMA_MODEL,
        operating_mode=mode_setting,
    )

    params = task.parameters_json or {}
    logs: list[dict[str, Any]] = [
        {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "stage": "planning",
            "message": f"Interpreted task '{task.task_type}' for organization '{org.name}'.",
        }
    ]

    # Case A: Linked to competition campaign_XX -> run full CampaignAgentOrchestrator with 8 dynamic tools & ML advisory
    if campaign and campaign.source_campaign_id:
        orch = CampaignAgentOrchestrator(settings=agent_settings)
        target_as_of = str(params.get("as_of") or campaign.as_of or "2026-12-31")
        matching_cases = [r for r in orch.requests if r["campaign_id"] == campaign.source_campaign_id]
        exact_case = next((r for r in matching_cases if r["as_of"] == target_as_of), matching_cases[0] if matching_cases else None)
        req_input = CampaignAgentRequest(
            case_id=exact_case["case_id"] if exact_case else None,
            campaign_id=campaign.source_campaign_id,
            question=task.user_request,
            as_of=target_as_of,
            budget_usd=float(params.get("budget_usd") or campaign.budget_usd or 100.0),
            objective=params.get("objective") or campaign.objective or "cost_per_outcome",
            success_event=params.get("success_event") or campaign.success_event or "",
            secondary_metric=params.get("secondary_metric") if "secondary_metric" in params else campaign.secondary_metric,
            secondary_operator=campaign.secondary_operator or "<=",
            secondary_limit_pct=campaign.secondary_limit_pct,
        )
        res = orch.run(req_input)
        for step in res.steps:
            logs.append({
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "stage": "tool_execution",
                "iteration": step.iteration,
                "tool": step.selected_tool,
                "selection_source": step.selection_source,
                "duration_ms": step.tool_record.duration_ms,
                "summary": step.tool_record.summary,
            })

        result_payload = {
            "allocations": res.allocations,
            "unallocated_budget_usd": res.unallocated_budget_usd,
            "decision_metrics": res.decision_metrics,
            "creative_recommendations": res.creative_recommendations,
            "comparisons": res.comparisons,
            "alternatives_considered": res.alternatives_considered,
            "missing_information": res.missing_information,
            "rationale": res.rationale,
            "concise_summary": res.concise_reasoning_summary,
            "recommended_next_action": res.recommended_next_action,
            "ml_insights": res.ml_insights,
            "evaluation": res.evaluation,
        }
        task.operating_mode = res.operating_mode
        task.model_used = res.model_used
        task.tools_selected_json = [s.selected_tool for s in res.steps]
        task.evidence_refs_json = res.evidence_refs
        task.execution_logs_json = logs
        task.result_json = result_payload

    else:
        # Case B: Organization-native campaign / strategy / creative task using org DB tables
        scopes = (
            db.query(CampaignScope)
            .filter(CampaignScope.organization_id == org.id, CampaignScope.campaign_id == campaign.id)
            .all()
            if campaign
            else []
        )
        ads = (
            db.query(AdVariant)
            .filter(AdVariant.organization_id == org.id, AdVariant.campaign_id == campaign.id)
            .all()
            if campaign
            else []
        )
        creatives = (
            db.query(CreativeAsset)
            .filter(CreativeAsset.organization_id == org.id, CreativeAsset.campaign_id == campaign.id)
            .all()
            if campaign
            else []
        )
        ev_rows = (
            db.query(EvidenceRecord)
            .filter(EvidenceRecord.organization_id == org.id)
            .filter(EvidenceRecord.campaign_id == campaign.id if campaign else True)
            .all()
        )

        budget = float(params.get("budget_usd") or (campaign.budget_usd if campaign else 0.0))
        eligible_scopes = [s for s in scopes if s.eligible]
        tools_used = ["org_context_retriever", "validate_scope_and_budget"]
        logs.append({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "stage": "tool_execution",
            "tool": "validate_scope_and_budget",
            "summary": f"Checked {len(scopes)} scopes ({len(eligible_scopes)} eligible) and {len(ads)} ad variants.",
        })

        if creatives:
            tools_used.append("inspect_creatives")
            logs.append({
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "stage": "tool_execution",
                "tool": "inspect_creatives",
                "summary": f"Reviewed {len(creatives)} uploaded creative asset(s).",
            })

        evidence_refs = [
            {"source_id": e.source_ref_id, "detail": f"{e.title}: {e.summary}"}
            for e in ev_rows
        ]
        missing: list[str] = []
        allocations: list[dict[str, Any]] = []

        if not eligible_scopes or not ads:
            missing.append("Add at least one eligible scope and one ad variant with settled outcome evidence to allocate budget.")
        elif not any(e.source_type in {"outcome", "csv_upload", "delivery"} for e in ev_rows):
            missing.append("Upload settled delivery/outcome evidence (CSV or external integration) before funding placements.")
        else:
            # Deterministic split respecting scope & ad caps
            remaining = budget
            for ad in ads:
                for sc in eligible_scopes:
                    if remaining <= 0:
                        break
                    room = remaining
                    if sc.max_spend_usd is not None:
                        room = min(room, sc.max_spend_usd)
                    if ad.max_spend_usd is not None:
                        room = min(room, ad.max_spend_usd)
                    if room > 0:
                        allocations.append({
                            "ad_variant_id": ad.name,
                            "scope": {"scope_id": sc.name},
                            "allocation_usd": round(room, 2),
                        })
                        remaining = round(remaining - room, 2)

        allocated_total = round(sum(a["allocation_usd"] for a in allocations), 2)
        unallocated = round(max(0.0, budget - allocated_total), 2)

        rationale = (
            f"Evaluated {len(eligible_scopes)} eligible scope(s), {len(ads)} ad variant(s), "
            f"and {len(evidence_refs)} evidence record(s) for '{campaign.name if campaign else org.name}'. "
            + (
                f"Proposed ${allocated_total:.2f} in constrained allocations (${unallocated:.2f} unallocated)."
                if allocations
                else f"Kept ${budget:.2f} unallocated pending settled performance evidence."
            )
        )

        result_payload = {
            "allocations": allocations,
            "unallocated_budget_usd": unallocated,
            "decision_metrics": [],
            "creative_recommendations": [
                {
                    "ad_variant_id": cr.filename,
                    "element": "uploaded_media",
                    "proposed_change": f"Reviewed {cr.asset_type} ({cr.width}x{cr.height}, tone={cr.dominant_tone}).",
                    "reference": cr.filename,
                }
                for cr in creatives[:5]
            ],
            "comparisons": [],
            "missing_information": missing,
            "rationale": rationale,
            "concise_summary": rationale,
            "recommended_next_action": (
                "Review and approve proposed budget allocations below."
                if allocations
                else "Upload CSV performance evidence or link a competition preset campaign to generate funded allocations."
            ),
        }
        task.operating_mode = "free_hosted_deterministic"
        task.model_used = None
        task.tools_selected_json = tools_used
        task.evidence_refs_json = evidence_refs
        task.execution_logs_json = logs
        task.result_json = result_payload

    # Create ApprovalRequest whenever consequential budget allocations or experiments are proposed
    allocs = (task.result_json or {}).get("allocations") or []
    total_impact = round(sum(float(a.get("allocation_usd") or 0.0) for a in allocs), 2)
    if allocs:
        approval = ApprovalRequest(
            organization_id=org.id,
            task_id=task.id,
            campaign_id=campaign.id if campaign else None,
            requested_by=task.user_id,
            action_type="budget_allocation",
            title=f"Approve ${total_impact:.2f} budget allocation for {campaign.name if campaign else 'Campaign'}",
            proposed_changes_json={"allocations": allocs, "unallocated_budget_usd": task.result_json.get("unallocated_budget_usd")},
            budget_impact_usd=total_impact,
            warnings_json=task.result_json.get("missing_information", []),
            supporting_evidence_json=task.evidence_refs_json[:8],
            status="pending",
        )
        db.add(approval)
        task.status = "awaiting_approval"
    else:
        task.status = "completed"

    task.completed_at = datetime.now(timezone.utc)
    db.flush()
    return task.result_json
