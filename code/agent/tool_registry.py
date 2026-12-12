"""Modular dynamic tool registry with Pydantic validation, timing, and logging."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from typing import Any, Callable
from pydantic import BaseModel, ValidationError

from .schemas import EvidenceState, ToolDefinitionSchema, ToolExecutionRecord

logger = logging.getLogger("campaign_agent.tools")


@dataclass
class RegisteredTool:
    """Metadata and callable for a registered agent tool."""

    name: str
    description: str
    evidence_sources: list[str]
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    handler: Callable[[BaseModel, dict[str, Any], EvidenceState, dict[str, Any]], dict[str, Any]]


class ToolRegistry:
    """Central registry managing schema validation, duplicate protection, and execution metrics."""

    def __init__(self) -> None:
        self._tools: dict[str, RegisteredTool] = {}

    def register(self, tool: RegisteredTool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Duplicate tool registration: {tool.name}")
        self._tools[tool.name] = tool

    def get(self, name: str) -> RegisteredTool | None:
        return self._tools.get(name)

    def list_definitions(self) -> list[dict[str, Any]]:
        defs: list[dict[str, Any]] = []
        for tool in self._tools.values():
            schema = ToolDefinitionSchema(
                name=tool.name,
                description=tool.description,
                evidence_sources=tool.evidence_sources,
                input_schema=tool.input_model.model_json_schema(),
                output_schema=tool.output_model.model_json_schema(),
            )
            defs.append(schema.model_dump())
        return defs

    def tool_names(self) -> list[str]:
        return list(self._tools.keys())

    @staticmethod
    def signature(tool_name: str, arguments: dict[str, Any]) -> str:
        return f"{tool_name}:{json.dumps(arguments, sort_keys=True, default=str)}"

    def execute(
        self,
        *,
        iteration: int,
        tool_name: str,
        raw_arguments: dict[str, Any],
        request: dict[str, Any],
        state: EvidenceState,
        data: dict[str, Any],
        seen_signatures: set[str],
    ) -> ToolExecutionRecord:
        tool = self._tools.get(tool_name)
        if tool is None:
            return ToolExecutionRecord(
                iteration=iteration,
                tool_name=tool_name,
                arguments=raw_arguments,
                status="error",
                duration_ms=0.0,
                summary=f"Unknown tool '{tool_name}'.",
                error=f"Tool '{tool_name}' is not registered.",
            )

        try:
            validated_args = tool.input_model.model_validate(raw_arguments)
        except ValidationError as exc:
            return ToolExecutionRecord(
                iteration=iteration,
                tool_name=tool_name,
                arguments=raw_arguments,
                status="error",
                duration_ms=0.0,
                summary=f"Invalid arguments for tool '{tool_name}'.",
                error=str(exc),
            )

        normalized_args = validated_args.model_dump()
        sig = self.signature(tool_name, normalized_args)
        if sig in seen_signatures:
            return ToolExecutionRecord(
                iteration=iteration,
                tool_name=tool_name,
                arguments=normalized_args,
                status="skipped_duplicate",
                duration_ms=0.0,
                summary=f"Skipped duplicate call to '{tool_name}' with identical arguments.",
            )

        seen_signatures.add(sig)
        t0 = time.perf_counter()
        try:
            raw_output = tool.handler(validated_args, request, state, data)
            validated_output = tool.output_model.model_validate(raw_output)
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            out_dict = validated_output.model_dump()
            summary = str(out_dict.get("summary") or f"Executed {tool_name}.")
            evidence_ids = list(out_dict.get("evidence_ids") or [])
            logger.info("tool=%s status=success duration_ms=%.2f", tool_name, duration_ms)
            return ToolExecutionRecord(
                iteration=iteration,
                tool_name=tool_name,
                arguments=normalized_args,
                status="success",
                duration_ms=duration_ms,
                summary=summary,
                evidence_ids=evidence_ids,
                output=out_dict,
            )
        except Exception as exc:
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            logger.exception("tool=%s status=error duration_ms=%.2f", tool_name, duration_ms)
            return ToolExecutionRecord(
                iteration=iteration,
                tool_name=tool_name,
                arguments=normalized_args,
                status="error",
                duration_ms=duration_ms,
                summary=f"Tool '{tool_name}' failed: {exc}",
                error=str(exc),
            )

