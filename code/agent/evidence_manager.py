"""Evidence state manager, gap detection, cutoff enforcement, and sufficiency assessment."""

from __future__ import annotations

import re
from typing import Any

from .schemas import EvidenceState


_TEST_QUESTION_RE = re.compile(
    r"\b(a/b|ab\s+test|test|compare|comparison|experiment|arm|slot|opening|variant)\b",
    re.IGNORECASE,
)


class EvidenceManager:
    """Tracks retrieved evidence, identifies gaps, and assesses sufficiency."""

    def __init__(self, data: dict[str, Any]) -> None:
        self.data = data

    def create_state(self, request: dict[str, Any]) -> EvidenceState:
        return EvidenceState(
            case_id=request["case_id"],
            campaign_id=request["campaign_id"],
            as_of=request["as_of"],
        )

    def add_evidence_ref(
        self,
        state: EvidenceState,
        source_id: str | None,
        detail: str,
    ) -> bool:
        if not source_id or source_id in state.seen_source_ids:
            return False
        state.seen_source_ids.append(source_id)
        state.evidence_refs.append({"source_id": source_id, "detail": detail})
        return True

    def _has_ab_records_for_case(self, state: EvidenceState, request: dict[str, Any]) -> bool:
        if state.candidates:
            tests_by_delivery = self.data.get("tests_by_delivery", {})
            return any(tests_by_delivery.get(c["delivery_id"]) for c in state.candidates)
        return False

    def _has_video_or_visual_constraints(self, state: EvidenceState) -> bool:
        if not state.candidates:
            # Check if campaign has ads in catalog
            ads = self.data.get("ads", {})
            return any(
                a.get("campaign_id") == state.campaign_id and a.get("ad_source") == "campaign"
                for a in ads.values()
            )
        videos = self.data.get("videos_by_delivery", {})
        return any(
            c.get("ad_limit") is not None
            or (c.get("ad", {}).get("media_path") or "").endswith(".mp4")
            or bool(videos.get(c["delivery_id"]))
            or bool(c.get("ad", {}).get("media_path"))
            for c in state.candidates
        )

    def identify_gaps(self, state: EvidenceState, request: dict[str, Any]) -> list[str]:
        """Determine remaining information gaps based on current evidence state."""
        gaps: list[str] = []

        if not state.brief_loaded:
            gaps.append("missing_campaign_brief")

        if not state.scopes_checked or not state.ad_limits_checked:
            gaps.append("missing_scope_and_budget")

        if not state.performance_checked:
            gaps.append("missing_performance_evidence")

        if request.get("secondary_metric") and not state.secondary_checked:
            gaps.append("missing_secondary_metric_analysis")

        if not state.creatives_inspected and self._has_video_or_visual_constraints(state):
            gaps.append("missing_creative_inspection")

        question = request.get("question") or ""
        needs_experiment_check = bool(
            self._has_ab_records_for_case(state, request)
            or _TEST_QUESTION_RE.search(question)
        )
        if not state.experiments_checked and needs_experiment_check:
            gaps.append("missing_ab_experiment_check")

        if not state.proposal_checked and _TEST_QUESTION_RE.search(question):
            gaps.append("missing_experiment_proposal_check")

        if not state.economics_verified:
            gaps.append("missing_evidence_verification")

        return gaps

    def assess_sufficiency(
        self,
        state: EvidenceState,
        request: dict[str, Any],
    ) -> dict[str, Any]:
        """Evaluate whether collected evidence is sufficient to finalize a decision."""
        gaps = self.identify_gaps(state, request)
        confirmed_candidates = [
            item
            for item in state.aggregates
            if item.get("primary_status") == "confirmed"
            and (item.get("outcomes") or 0) > 0
            and (
                not request.get("secondary_metric")
                or (
                    item.get("secondary_status") == "confirmed"
                    and item.get("secondary_pass") is True
                )
            )
        ]

        ready_for_decision = len(gaps) == 0
        sufficient_for_funding = ready_for_decision and len(confirmed_candidates) > 0 and not any(
            "signed" in msg.lower() for msg in state.missing_information
        )
        return {
            "ready_for_decision": ready_for_decision,
            "sufficient_for_funding": sufficient_for_funding,
            "remaining_gaps": gaps,
            "confirmed_eligible_pairs": len(confirmed_candidates),
            "missing_information": list(dict.fromkeys(state.missing_information)),
        }

    def snapshot(self, state: EvidenceState) -> dict[str, Any]:
        """Compact, token-efficient summary of current evidence for LLM planning."""
        return {
            "case_id": state.case_id,
            "campaign_id": state.campaign_id,
            "as_of": state.as_of,
            "brief_loaded": state.brief_loaded,
            "scopes_checked": state.scopes_checked,
            "eligible_scope_count": len(state.eligible_scopes),
            "performance_checked": state.performance_checked,
            "candidate_deliveries": len(state.candidates),
            "aggregate_pairs": len(state.aggregates),
            "secondary_checked": state.secondary_checked,
            "creatives_inspected": state.creatives_inspected,
            "experiments_checked": state.experiments_checked,
            "proposal_checked": state.proposal_checked,
            "economics_verified": state.economics_verified,
            "evidence_ref_count": len(state.evidence_refs),
            "missing_information": state.missing_information[:6],
        }

