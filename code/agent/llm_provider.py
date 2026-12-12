"""Provider-independent LLM interface with zero-cost Ollama and deterministic fallback."""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from typing import Any

from .schemas import AgentSettingsConfig, ResolvedMode


class LLMResponseError(RuntimeError):
    """Raised when an LLM endpoint fails or produces unusable output."""


class BaseLLMProvider(ABC):
    """Abstract interface for zero-cost LLM providers."""

    provider_name: str = "base"

    @abstractmethod
    def health(self) -> dict[str, Any]:
        """Return connectivity and model availability status."""

    @abstractmethod
    def select_next_tool(
        self,
        *,
        request_summary: dict[str, Any],
        gaps: list[str],
        tools: list[dict[str, Any]],
        completed_tools: list[str],
        evidence_snapshot: dict[str, Any],
    ) -> dict[str, Any]:
        """Choose the next tool to invoke and provide a concise justification."""

    @abstractmethod
    def synthesize_summary(
        self,
        *,
        request_summary: dict[str, Any],
        decision_payload: dict[str, Any],
        evidence_refs: list[dict[str, str]],
        missing_information: list[str],
    ) -> dict[str, Any]:
        """Generate a concise, evidence-grounded explanation without modifying numbers."""


class OllamaProvider(BaseLLMProvider):
    """Local open-source LLM provider backed by Ollama HTTP API."""

    provider_name = "ollama"

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "qwen2.5:3b",
        timeout_seconds: int = 30,
        max_retries: int = 1,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    def _http_json(
        self,
        path: str,
        payload: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        data = None
        headers = {"Accept": "application/json"}
        method = "GET"
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
            method = "POST"

        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout_seconds) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError) as exc:
            raise LLMResponseError(f"Ollama request to {path} failed: {exc}") from exc

    def list_models(self) -> list[dict[str, Any]]:
        """List locally installed models from Ollama /api/tags."""
        payload = self._http_json("/api/tags", timeout=min(1.5, float(self.timeout_seconds)))
        return payload.get("models", []) if isinstance(payload, dict) else []

    def health(self) -> dict[str, Any]:
        """Verify Ollama reachability and whether the configured model is installed."""
        try:
            models = self.list_models()
            names = [m.get("name", "") for m in models if isinstance(m, dict)]
            model_available = any(
                name == self.model or name.split(":")[0] == self.model.split(":")[0]
                for name in names
            )
            return {
                "provider": "ollama",
                "base_url": self.base_url,
                "reachable": True,
                "configured_model": self.model,
                "model_available": model_available,
                "installed_models": names,
                "error": None if model_available else f"Model '{self.model}' not pulled locally.",
            }
        except LLMResponseError as exc:
            return {
                "provider": "ollama",
                "base_url": self.base_url,
                "reachable": False,
                "configured_model": self.model,
                "model_available": False,
                "installed_models": [],
                "error": str(exc),
            }

    @staticmethod
    def _extract_json_object(text: str) -> dict[str, Any]:
        """Parse a JSON object from plain text or fenced markdown."""
        cleaned = text.strip()
        fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
        if fenced:
            cleaned = fenced.group(1)
        else:
            brace_match = re.search(r"\{.*\}", cleaned, re.DOTALL)
            if brace_match:
                cleaned = brace_match.group(0)
        parsed = json.loads(cleaned)
        if not isinstance(parsed, dict):
            raise LLMResponseError("Model response JSON was not an object.")
        return parsed

    def _chat_with_retry(self, payload: dict[str, Any]) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                return self._http_json("/api/chat", payload=payload)
            except LLMResponseError as exc:
                last_error = exc
                if attempt < self.max_retries:
                    time.sleep(0.35)
        raise LLMResponseError(str(last_error or "Unknown Ollama failure"))

    def select_next_tool(
        self,
        *,
        request_summary: dict[str, Any],
        gaps: list[str],
        tools: list[dict[str, Any]],
        completed_tools: list[str],
        evidence_snapshot: dict[str, Any],
    ) -> dict[str, Any]:
        """Select the next tool via native tool calling or controlled JSON adapter."""
        ollama_tools = [
            {
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool["description"],
                    "parameters": tool["input_schema"],
                },
            }
            for tool in tools
        ]
        system_prompt = (
            "You are an evidence-grounded campaign investigation planner. "
            "Pick exactly ONE next tool from the provided registry to resolve the top evidence gap, "
            "or return action='terminate' when evidence is sufficient. "
            "Never invent numbers or call tools already in completed_tools unless arguments differ. "
            "Return concise JSON: {\"tool_name\": \"...\", \"arguments\": {...}, \"reason\": \"...\"}."
        )
        user_prompt = json.dumps(
            {
                "request": request_summary,
                "current_gaps": gaps,
                "completed_tools": completed_tools,
                "evidence_snapshot": evidence_snapshot,
                "available_tool_names": [t["name"] for t in tools],
            },
            ensure_ascii=False,
        )

        # First try native tool calling + JSON fallback adapter
        payload: dict[str, Any] = {
            "model": self.model,
            "stream": False,
            "options": {"temperature": 0.0, "num_predict": 256},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "tools": ollama_tools,
        }

        try:
            response = self._chat_with_retry(payload)
        except LLMResponseError:
            # Retry without native tools parameter for models that lack tool-call template support
            payload.pop("tools", None)
            payload["format"] = "json"
            response = self._chat_with_retry(payload)

        message = response.get("message", {}) if isinstance(response, dict) else {}
        prompt_tokens = int(response.get("prompt_eval_count") or 0)
        completion_tokens = int(response.get("eval_count") or 0)

        native_calls = message.get("tool_calls") or []
        if native_calls:
            fn = native_calls[0].get("function", {})
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                args = json.loads(args)
            return {
                "tool_name": fn.get("name"),
                "arguments": args if isinstance(args, dict) else {},
                "reason": (message.get("content") or "Selected via Ollama native tool calling.").strip()[:240],
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "adapter_used": "native_tool_call",
            }

        content = message.get("content") or ""
        try:
            parsed = self._extract_json_object(content)
        except Exception as exc:
            raise LLMResponseError(f"Could not parse controlled JSON tool selection: {exc}") from exc

        return {
            "tool_name": parsed.get("tool_name") or parsed.get("action"),
            "arguments": parsed.get("arguments") if isinstance(parsed.get("arguments"), dict) else {},
            "reason": str(parsed.get("reason") or "Selected via Ollama JSON orchestration adapter.")[:240],
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "adapter_used": "json_adapter",
        }

    def synthesize_summary(
        self,
        *,
        request_summary: dict[str, Any],
        decision_payload: dict[str, Any],
        evidence_refs: list[dict[str, str]],
        missing_information: list[str],
    ) -> dict[str, Any]:
        """Produce a concise executive summary grounded strictly in deterministic outputs."""
        prompt = {
            "instruction": (
                "Write a 2-3 sentence concise reasoning summary strictly grounded in the deterministic decision. "
                "Do not alter any dollar amounts, counts, or status labels. "
                "Return JSON: {\"concise_summary\": \"...\", \"recommended_next_action\": \"...\"}."
            ),
            "request": request_summary,
            "allocations": decision_payload.get("allocations", []),
            "unallocated_budget_usd": decision_payload.get("unallocated_budget_usd"),
            "missing_information": missing_information,
            "evidence_count": len(evidence_refs),
        }
        payload = {
            "model": self.model,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.1, "num_predict": 220},
            "messages": [
                {
                    "role": "system",
                    "content": "You summarize campaign budget decisions accurately without inventing metrics or modifying constraints.",
                },
                {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)},
            ],
        }
        response = self._chat_with_retry(payload)
        message = response.get("message", {}) if isinstance(response, dict) else {}
        parsed = self._extract_json_object(message.get("content") or "{}")
        return {
            "concise_summary": str(parsed.get("concise_summary") or "").strip(),
            "recommended_next_action": str(parsed.get("recommended_next_action") or "").strip(),
            "prompt_tokens": int(response.get("prompt_eval_count") or 0),
            "completion_tokens": int(response.get("eval_count") or 0),
        }


class DeterministicFallbackProvider(BaseLLMProvider):
    """Zero-cost deterministic provider used when Ollama is unavailable or in free hosted mode."""

    provider_name = "deterministic_fallback"

    def __init__(self, reason: str = "Hosted / deterministic fallback mode active.") -> None:
        self.reason = reason

    def health(self) -> dict[str, Any]:
        return {
            "provider": self.provider_name,
            "base_url": None,
            "reachable": True,
            "configured_model": None,
            "model_available": False,
            "installed_models": [],
            "note": self.reason,
        }

    def select_next_tool(
        self,
        *,
        request_summary: dict[str, Any],
        gaps: list[str],
        tools: list[dict[str, Any]],
        completed_tools: list[str],
        evidence_snapshot: dict[str, Any],
    ) -> dict[str, Any]:
        raise LLMResponseError("Deterministic fallback uses gap-driven deterministic planner directly.")

    def synthesize_summary(
        self,
        *,
        request_summary: dict[str, Any],
        decision_payload: dict[str, Any],
        evidence_refs: list[dict[str, str]],
        missing_information: list[str],
    ) -> dict[str, Any]:
        return {
            "concise_summary": "",
            "recommended_next_action": "",
            "prompt_tokens": 0,
            "completion_tokens": 0,
        }


def resolve_provider(
    settings: AgentSettingsConfig,
) -> tuple[BaseLLMProvider, ResolvedMode, dict[str, Any]]:
    """Resolve the active LLM provider and honest operating mode."""
    requested_mode = settings.operating_mode
    env_hosted = os.getenv("HOSTED_MODE", "").lower() in {"1", "true", "yes"}

    if requested_mode == "free_hosted" or (requested_mode == "auto" and env_hosted):
        provider = DeterministicFallbackProvider(
            "Free Hosted Mode active: deterministic decision engine and gap-driven orchestrator (no local Ollama endpoint)."
        )
        return provider, "free_hosted_deterministic", provider.health()

    ollama = OllamaProvider(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        timeout_seconds=settings.request_timeout_seconds,
    )
    status = ollama.health()
    if status["reachable"] and status["model_available"]:
        return ollama, "local_ai", status

    fallback_reason = status.get("error") or "Ollama server or configured model is unavailable."
    fallback = DeterministicFallbackProvider(
        f"Ollama unavailable ({fallback_reason}); using transparent deterministic orchestration fallback."
    )
    return fallback, "local_deterministic_fallback", status
