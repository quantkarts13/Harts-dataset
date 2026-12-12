"""API request and response Pydantic schemas."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class AgentRunAPIRequest(BaseModel):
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
    mode_override: Literal["auto", "local_ai", "free_hosted"] | None = None
    background: bool = False


class SettingsUpdateRequest(BaseModel):
    ollama_base_url: str | None = None
    ollama_model: str | None = None
    operating_mode: Literal["auto", "local_ai", "free_hosted"] | None = None
    max_tool_calls: int | None = Field(default=None, ge=1, le=25)
    max_iterations: int | None = Field(default=None, ge=1, le=20)
    request_timeout_seconds: int | None = Field(default=None, ge=5, le=180)

