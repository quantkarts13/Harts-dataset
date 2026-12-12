"""Tool 1: Campaign brief and request objective retrieval."""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field

from ..schemas import EvidenceState
from ..tool_registry import RegisteredTool


class BriefInput(BaseModel):
    campaign_id: str | None = Field(default=None, description="Campaign identifier (e.g. campaign_03).")


class BriefOutput(BaseModel):
    campaign_id: str
    brief_found: bool
    brief_file: str | None = None
    objective: str
    success_event: str
    budget_usd: float
    as_of: str
    secondary_metric: str | None = None
    excerpt: str
    summary: str
    evidence_ids: list[str] = Field(default_factory=list)


def _handle(
    args: BriefInput,
    request: dict[str, Any],
    state: EvidenceState,
    data: dict[str, Any],
) -> dict[str, Any]:
    campaign_id = args.campaign_id or request["campaign_id"]
    brief = data.get("briefs_by_campaign", {}).get(campaign_id)
    state.brief_loaded = True
    if brief:
        state.brief_data = {
            "campaign_id": campaign_id,
            "file": brief["file"],
            "content": brief["content"],
        }
        excerpt = brief["content"][:420].strip()
    else:
        state.brief_data = {"campaign_id": campaign_id, "file": None, "content": ""}
        excerpt = "No matching markdown brief file found; relying on structured request parameters."
        state.missing_information.append(f"Campaign brief markdown for {campaign_id} was not found.")

    budget_val = float(request.get("budget_usd") or 0.0)
    return {
        "campaign_id": campaign_id,
        "brief_found": bool(brief),
        "brief_file": brief["file"] if brief else None,
        "objective": request.get("objective", ""),
        "success_event": request.get("success_event", ""),
        "budget_usd": budget_val,
        "as_of": request.get("as_of", ""),
        "secondary_metric": request.get("secondary_metric") or None,
        "excerpt": excerpt,
        "summary": (
            f"Loaded campaign brief ({brief['file']}) for {campaign_id}; "
            f"objective={request.get('objective')}, event={request.get('success_event')}, "
            f"budget=${budget_val:.2f}, cutoff={request.get('as_of')}."
            if brief
            else f"Structured brief parsed for {campaign_id} (no markdown brief file found)."
        ),
        "evidence_ids": [request["case_id"]],
    }


def build_brief_tool() -> RegisteredTool:
    return RegisteredTool(
        name="get_campaign_brief",
        description="Retrieve the client's campaign brief, qualifying outcome definition, objective, budget, and secondary metric rule.",
        evidence_sources=["dataset/campaign_briefs/", "dataset/marketing_requests.csv"],
        input_model=BriefInput,
        output_model=BriefOutput,
        handler=_handle,
    )

