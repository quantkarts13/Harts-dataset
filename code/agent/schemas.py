"""Pydantic schemas for the autonomous campaign agent, tools, and traces."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


OperatingMode = Literal["auto", "local_ai", "free_hosted"]
ResolvedMode = Literal["local_ai", "free_hosted_deterministic", "local_deterministic_fallback"]


class AgentSettingsConfig(BaseModel):
    """Runtime settings for agent execution and LLM connectivity."""

    llm_provider: str = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    operating_mode: OperatingMode = "auto"
    max_tool_calls: int = Field(default=10, ge=1, le=25)
    max_iterations: int = Field(default=8, ge=1, le=20)
    request_timeout_seconds: int = Field(default=30, ge=5, le=180)


class CampaignAgentRequest(BaseModel):
    """Input request for an autonomous agent investigation."""

    case_id: str | None = None
    campaign_id: str | None = None
    question: str = ""
    as_of: str = "2026-12-31"
    decision_deadline: str | None = None
    budget_usd: float = Field(default=100.0, ge=0.0)
    objective: Literal["cost_per_outcome", "max_confirmed_outcomes", "net_value"] = "cost_per_outcome"
    success_event: str = ""
    outcome_value_usd: float | None = None
    incentive_cost_usd: float | None = None
    secondary_metric: str | None = None
    secondary_operator: str | None = "<="
    secondary_limit_pct: float | None = None
    mode_override: OperatingMode | None = None


class ToolDefinitionSchema(BaseModel):
    """Metadata describing a registered tool."""

    name: str
    description: str
    evidence_sources: list[str]
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]


class ToolExecutionRecord(BaseModel):
    """Auditable record of a single tool invocation."""

    iteration: int
    tool_name: str
    arguments: dict[str, Any]
    status: Literal["success", "error", "skipped_duplicate"]
    duration_ms: float
    summary: str
    evidence_ids: list[str] = Field(default_factory=list)
    output: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class InvestigationStep(BaseModel):
    """Single step in the autonomous investigation loop."""

    iteration: int
    gaps_identified: list[str]
    selected_tool: str
    selection_source: Literal["ollama_llm", "deterministic_planner", "fallback_after_llm_error"]
    concise_reason: str
    tool_record: ToolExecutionRecord
    sufficiency_after_step: bool


class EvidenceState(BaseModel):
    """Mutable evidence accumulator maintained across an investigation."""

    case_id: str
    campaign_id: str
    as_of: str
    brief_loaded: bool = False
    brief_data: dict[str, Any] = Field(default_factory=dict)
    scopes_checked: bool = False
    eligible_scopes: list[dict[str, Any]] = Field(default_factory=list)
    all_scopes: list[dict[str, Any]] = Field(default_factory=list)
    ad_limits_checked: bool = False
    performance_checked: bool = False
    candidates: list[dict[str, Any]] = Field(default_factory=list)
    aggregates: list[dict[str, Any]] = Field(default_factory=list)
    creatives_inspected: bool = False
    creative_details: list[dict[str, Any]] = Field(default_factory=list)
    creative_recommendations: list[dict[str, Any]] = Field(default_factory=list)
    experiments_checked: bool = False
    analyzed_comparisons: list[dict[str, Any]] = Field(default_factory=list)
    pending_comparisons: list[dict[str, Any]] = Field(default_factory=list)
    secondary_checked: bool = False
    secondary_summary: list[dict[str, Any]] = Field(default_factory=list)
    proposal_checked: bool = False
    proposed_comparisons: list[dict[str, Any]] = Field(default_factory=list)
    economics_verified: bool = False
    missing_information: list[str] = Field(default_factory=list)
    evidence_refs: list[dict[str, str]] = Field(default_factory=list)
    seen_source_ids: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class AgentDecisionResult(BaseModel):
    """Final traceable campaign decision output."""

    run_id: str
    case_id: str
    campaign_id: str
    status: Literal["completed", "failed"]
    operating_mode: ResolvedMode
    provider: str
    model_used: str | None = None
    llm_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    termination_reason: str
    iterations: int
    tool_calls_count: int
    duration_ms: float
    allocations: list[dict[str, Any]]
    unallocated_budget_usd: float
    decision_metrics: list[dict[str, Any]]
    creative_recommendations: list[dict[str, Any]]
    comparisons: list[dict[str, Any]]
    evidence_refs: list[dict[str, str]]
    rationale: str
    concise_reasoning_summary: str
    alternatives_considered: list[dict[str, Any]]
    missing_information: list[str]
    evidence_sufficiency: dict[str, Any]
    recommended_next_action: str
    ml_insights: dict[str, Any] = Field(default_factory=dict)
    evaluation: dict[str, Any] = Field(default_factory=dict)
    steps: list[InvestigationStep] = Field(default_factory=list)

