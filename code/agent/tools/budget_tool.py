"""Tool 5: Scope eligibility, spend caps, and date-applicable ad limit validation."""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field

from ..engine_bridge import get_engine_module
from ..schemas import EvidenceState
from ..tool_registry import RegisteredTool


class BudgetInput(BaseModel):
    case_id: str | None = Field(default=None, description="Scored or ad-hoc case ID.")


class BudgetOutput(BaseModel):
    case_id: str
    total_scopes: int
    eligible_scopes: int
    ineligible_or_unknown_scopes: int
    applicable_ad_limits_count: int
    budget_usd: float
    evidence_ids: list[str]
    summary: str


def _handle(
    args: BudgetInput,
    request: dict[str, Any],
    state: EvidenceState,
    data: dict[str, Any],
) -> dict[str, Any]:
    engine = get_engine_module()
    case_id = args.case_id or request["case_id"]
    cutoff = request["as_of"]
    scopes = data.get("scopes_by_case", {}).get(case_id, [])

    eligible: list[dict[str, Any]] = []
    ineligible_count = 0
    evidence_ids: list[str] = []
    applicable_limits = 0

    for scope in scopes:
        sid = scope["scope_id"]
        is_elig = engine.eligible_scope(scope.get("eligible"))
        if is_elig:
            eligible.append(scope)
        else:
            ineligible_count += 1
            if scope.get("eligible") is None or str(scope.get("eligible")).strip() == "":
                state.missing_information.append(
                    f"Scope {sid} has unknown eligibility and is excluded from funding."
                )

        detail = (
            f"Request scope eligibility is {scope.get('eligible')}; "
            f"market {scope.get('country')} / {scope.get('region')}; "
            f"scope spend cap {scope.get('max_spend_usd')}."
        )
        if sid not in state.seen_source_ids:
            state.seen_source_ids.append(sid)
            state.evidence_refs.append({"source_id": sid, "detail": detail})
        evidence_ids.append(sid)

        # Check ad limits for deliveries in eligible scopes
        if is_elig:
            for delivery in data.get("deliveries_by_scope", {}).get(sid, []):
                if not engine.date_ok(delivery.get("delivery_date"), cutoff):
                    continue
                ad = data.get("ads", {}).get(delivery.get("ad_id"))
                if not ad or ad.get("ad_source") != "campaign" or ad.get("campaign_id") != request["campaign_id"]:
                    continue
                lim = engine.applicable_ad_limit(sid, ad["ad_id"], cutoff, data)
                if lim:
                    applicable_limits += 1
                    lid = lim.get("limit_id")
                    if lid and lid not in state.seen_source_ids:
                        cap = engine.n(lim.get("max_spend_usd"))
                        cap_text = f"${cap:.2f}" if cap is not None else "not specified"
                        state.seen_source_ids.append(lid)
                        state.evidence_refs.append(
                            {
                                "source_id": lid,
                                "detail": (
                                    f"Applicable spend/capacity limit for {ad['ad_id']} in {sid}: "
                                    f"max spend {cap_text}; remaining capacity {lim.get('remaining_capacity')}. "
                                    f"{lim.get('reason')}"
                                ),
                            }
                        )
                    if lid:
                        evidence_ids.append(lid)

    state.scopes_checked = True
    state.ad_limits_checked = True
    state.all_scopes = scopes
    state.eligible_scopes = eligible

    if not eligible:
        state.missing_information.append(
            f"No eligible scopes (eligible == 1) found for {case_id}."
        )

    return {
        "case_id": case_id,
        "total_scopes": len(scopes),
        "eligible_scopes": len(eligible),
        "ineligible_or_unknown_scopes": ineligible_count,
        "applicable_ad_limits_count": applicable_limits,
        "budget_usd": float(engine.n(request.get("budget_usd")) or 0.0),
        "evidence_ids": list(dict.fromkeys(evidence_ids)),
        "summary": (
            f"Validated {len(scopes)} scopes ({len(eligible)} eligible, {ineligible_count} excluded) "
            f"and {applicable_limits} date-applicable ad limits by {cutoff}."
        ),
    }


def build_budget_tool() -> RegisteredTool:
    return RegisteredTool(
        name="validate_scope_and_budget",
        description="Check scope eligibility, market/placement caps, and date-applicable ad spend/capacity limits by as_of.",
        evidence_sources=["dataset/case_scopes.sqlite", "dataset/ad_limits.sqlite"],
        input_model=BudgetInput,
        output_model=BudgetOutput,
        handler=_handle,
    )

