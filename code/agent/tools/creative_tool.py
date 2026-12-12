"""Tool 3: Creative metadata, video segment metrics, and visual tone inspection."""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field

from ..engine_bridge import get_engine_module
from ..schemas import EvidenceState
from ..tool_registry import RegisteredTool


class CreativeInput(BaseModel):
    campaign_id: str | None = Field(default=None)


class CreativeOutput(BaseModel):
    ads_inspected: int
    visual_compatibility_checks: list[dict[str, Any]]
    creative_recommendations: list[dict[str, Any]]
    inspection_scope_note: str
    evidence_ids: list[str]
    summary: str


def _handle(
    args: CreativeInput,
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

    creative_recs = engine.creatives(request, candidates, data)
    evidence_ids: list[str] = []
    checks: list[dict[str, Any]] = []
    seen_ads: set[str] = set()

    for c in candidates:
        aid = c["ad_id"]
        ad = c["ad"]
        compat = c.get("creative_compatibility", {})
        if aid not in seen_ads:
            seen_ads.add(aid)
            checks.append(
                {
                    "ad_id": aid,
                    "media_path": ad.get("media_path"),
                    "cta": ad.get("cta"),
                    "compatibility_status": compat.get("status"),
                    "compatible": compat.get("compatible"),
                    "observed_tone": compat.get("observed_tone"),
                }
            )
            if aid not in state.seen_source_ids:
                state.seen_source_ids.append(aid)
                state.evidence_refs.append(
                    {
                        "source_id": aid,
                        "detail": (
                            f"Campaign ad catalog record; source {ad.get('ad_source')}, "
                            f"brand {ad.get('brand')}, CTA {ad.get('cta')}, media {ad.get('media_path')}; "
                            f"observed visual compatibility {compat.get('status')} ({compat.get('observed_tone')})."
                        ),
                    }
                )
            evidence_ids.append(aid)

    for item in creative_recs:
        sid = item.get("source_id")
        if sid:
            if sid not in state.seen_source_ids:
                state.seen_source_ids.append(sid)
                state.evidence_refs.append(
                    {
                        "source_id": sid,
                        "detail": "Timestamped video-segment or active creative limit evidence supporting the recommendation.",
                    }
                )
            evidence_ids.append(sid)

    state.creatives_inspected = True
    state.creative_details = checks
    state.creative_recommendations = creative_recs

    return {
        "ads_inspected": len(checks),
        "visual_compatibility_checks": checks,
        "creative_recommendations": creative_recs,
        "inspection_scope_note": (
            "Inspected ad copy, CTA, media metadata, timestamped video segment metrics, "
            "and Pillow pixel foreground tone when required by an active limit. "
            "No ungrounded semantic CV claims made."
        ),
        "evidence_ids": list(dict.fromkeys(evidence_ids)),
        "summary": (
            f"Inspected {len(checks)} campaign creative(s) and generated {len(creative_recs)} "
            "evidence-backed creative recommendation(s)."
        ),
    }


def build_creative_tool() -> RegisteredTool:
    return RegisteredTool(
        name="inspect_creatives",
        description="Inspect ad copy, CTA, media metadata, Pillow visual tone constraints, and video segment metrics.",
        evidence_sources=["dataset/ads.sqlite", "dataset/video_segment_metrics.sqlite", "dataset/media/"],
        input_model=CreativeInput,
        output_model=CreativeOutput,
        handler=_handle,
    )

