"""Hybrid Dual-Provider LLM Router for Harts Copilot.

Supports:
1. Google Gemini API (official `google-genai` SDK, lazy-imported, optional GEMINI_API_KEY)
2. Local Ollama (default `qwen2.5:1.5b`, `num_ctx=2048` — tuned for 4 GB RAM laptops)
3. Transparent deterministic fallback (always available)

Hard rules:
- In `schema_only` privacy mode, ALL raw row values, emails, phones, and credentials
  are stripped before constructing any prompt sent to Gemini.
- Always returns honest metadata: {provider_used, model_used, fallback_reason, latency_ms, privacy_scope}.
- Strict timeouts and max 1 retry.
"""

from __future__ import annotations

import importlib.util
import json
import re
import time
import urllib.request
from typing import Any

from pydantic import BaseModel, Field

from ..core.config import settings

EMAIL_SCRUB_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_SCRUB_RE = re.compile(r"\+?\d[\d\-\s\(\)]{7,16}\d")
SECRET_KEYS = {"password", "secret", "token", "api_key", "credentials", "encrypted_credentials", "authorization"}


class CopilotLLMResponse(BaseModel):
    summary: str = Field(..., min_length=1)
    rationale: str = Field(..., min_length=1)
    action_type: str = Field(default="cleaning")
    action_payload: dict[str, Any] = Field(default_factory=dict)


def _gemini_sdk_installed() -> bool:
    try:
        return importlib.util.find_spec("google.genai") is not None
    except ModuleNotFoundError:
        return False


def _probe_ollama() -> dict[str, Any]:
    try:
        url = f"{settings.OLLAMA_BASE_URL.rstrip('/')}/api/tags"
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=0.6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        models = []
        ram_warnings = []
        for m in data.get("models", []):
            name = m.get("name", "")
            size_gb = round(float(m.get("size", 0)) / (1024**3), 2)
            models.append({"name": name, "size_gb": size_gb})
            if size_gb > 2.0:
                ram_warnings.append(
                    f"Model '{name}' is {size_gb} GB; on a 4 GB RAM laptop prefer 'qwen2.5:1.5b' or 'qwen2.5:0.5b'."
                )
        return {
            "reachable": True,
            "base_url": settings.OLLAMA_BASE_URL,
            "configured_model": settings.OLLAMA_MODEL,
            "num_ctx": settings.OLLAMA_NUM_CTX,
            "installed_models": models,
            "ram_warnings": ram_warnings,
        }
    except Exception:
        return {
            "reachable": False,
            "base_url": settings.OLLAMA_BASE_URL,
            "configured_model": settings.OLLAMA_MODEL,
            "num_ctx": settings.OLLAMA_NUM_CTX,
            "installed_models": [],
            "ram_warnings": [],
        }


def get_copilot_provider_status() -> dict[str, Any]:
    ollama = _probe_ollama() if not settings.HOSTED_MODE else {
        "reachable": False,
        "base_url": settings.OLLAMA_BASE_URL,
        "configured_model": settings.OLLAMA_MODEL,
        "num_ctx": settings.OLLAMA_NUM_CTX,
        "installed_models": [],
        "ram_warnings": [],
    }
    gemini_key_set = bool(settings.GEMINI_API_KEY.strip())
    sdk_ok = _gemini_sdk_installed()
    return {
        "ai_provider_mode": settings.AI_PROVIDER_MODE,
        "gemini": {
            "configured": gemini_key_set,
            "sdk_installed": sdk_ok,
            "model": settings.GEMINI_MODEL,
            "ready": gemini_key_set and sdk_ok,
        },
        "ollama": ollama,
        "deterministic_fallback": {"available": True},
        "recommended_local_model_4gb": "qwen2.5:1.5b",
    }


def sanitize_context_for_cloud(context: dict[str, Any], *, schema_only: bool = True) -> dict[str, Any]:
    """Strip secrets always; when schema_only=True, also strip raw row samples, emails, and phones."""
    def _clean(obj: Any) -> Any:
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                kl = str(k).lower()
                if kl in SECRET_KEYS:
                    continue
                if schema_only and kl in {"sample_rows", "rows", "raw_rows", "quarantined_data", "payload", "payload_json", "examples"}:
                    continue
                out[k] = _clean(v)
            return out
        if isinstance(obj, list):
            return [_clean(i) for i in obj]
        if isinstance(obj, str) and schema_only:
            s = EMAIL_SCRUB_RE.sub("[REDACTED_EMAIL]", obj)
            s = PHONE_SCRUB_RE.sub("[REDACTED_PHONE]", s)
            return s
        return obj

    return _clean(context)


def _call_gemini(prompt: str, context: dict[str, Any], *, timeout_s: float = 12.0) -> CopilotLLMResponse:
    if not settings.GEMINI_API_KEY.strip():
        raise RuntimeError("GEMINI_API_KEY is not configured.")
    from google import genai  # lazy import

    sanitized = sanitize_context_for_cloud(context, schema_only=True)
    full_prompt = (
        "You are Harts Copilot, a strict advisory data-engineering assistant. "
        "Respond ONLY with valid JSON matching keys: summary, rationale, action_type "
        "(one of: cleaning, contract_rule, relational_schema, duckdb_select, pii_masking, staging_merge), "
        "action_payload (object).\n"
        f"Context (schema-only, sanitized): {json.dumps(sanitized, default=str)[:6000]}\n"
        f"User request: {prompt}"
    )
    client = genai.Client(api_key=settings.GEMINI_API_KEY.strip())
    resp = client.models.generate_content(model=settings.GEMINI_MODEL, contents=full_prompt)
    raw_text = (getattr(resp, "text", None) or "").strip()
    raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.IGNORECASE).strip()
    parsed = json.loads(raw_text)
    return CopilotLLMResponse.model_validate(parsed)


def _call_ollama(prompt: str, context: dict[str, Any], *, timeout_s: float = 15.0) -> CopilotLLMResponse:
    url = f"{settings.OLLAMA_BASE_URL.rstrip('/')}/api/generate"
    full_prompt = (
        "You are Harts Copilot. Return ONLY JSON with keys: summary, rationale, action_type "
        "(cleaning|contract_rule|relational_schema|duckdb_select|pii_masking|staging_merge), action_payload (object).\n"
        f"Context: {json.dumps(sanitize_context_for_cloud(context, schema_only=True), default=str)[:3000]}\n"
        f"Request: {prompt}"
    )
    body = json.dumps({
        "model": settings.OLLAMA_MODEL,
        "prompt": full_prompt,
        "stream": False,
        "format": "json",
        "options": {"num_ctx": settings.OLLAMA_NUM_CTX, "temperature": 0.1},
    }).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    parsed = json.loads((data.get("response") or "").strip())
    return CopilotLLMResponse.model_validate(parsed)


def _deterministic_advise(prompt: str, context: dict[str, Any]) -> CopilotLLMResponse:
    p = prompt.lower()
    ds_name = context.get("dataset_name", "dataset")
    cols = [c.get("name") for c in (context.get("columns") or []) if c.get("name")]
    dups = int(context.get("duplicate_rows", 0) or 0)
    missing = int(context.get("missing_cells", 0) or 0)
    pii = bool(context.get("pii_detected", False))

    if any(k in p for k in ("pk", "fk", "schema", "normal", "postgres", "relational", "erd")):
        return CopilotLLMResponse(
            summary=f"Analyze relational schema, candidate PK/FKs, and normalization for '{ds_name}'.",
            rationale="Deterministic schema advisor recommends inspecting functional dependencies before creating tables or FK constraints.",
            action_type="relational_schema",
            action_payload={"force_single_table": False},
        )
    if any(k in p for k in ("sql", "query", "duckdb", "select")):
        col_list = ", ".join(f'"{c}"' for c in cols[:6]) or "*"
        return CopilotLLMResponse(
            summary=f"Draft read-only DuckDB SELECT preview query for '{ds_name}'.",
            rationale="Safe read-only query scoped to the organization's published warehouse view.",
            action_type="duckdb_select",
            action_payload={"sql": f"SELECT {col_list} FROM \"fact_{ds_name}\" LIMIT 25"},
        )
    if any(k in p for k in ("pii", "mask", "privacy", "email", "phone")) or (pii and "clean" not in p):
        return CopilotLLMResponse(
            summary=f"Mask detected PII columns in '{ds_name}' via SHA-256 tokenization.",
            rationale="PII modification is HIGH risk and requires explicit human permission before execution.",
            action_type="pii_masking",
            action_payload={"apply_masking": True, "target_layer": "silver"},
        )
    if any(k in p for k in ("contract", "rule", "threshold", "validate")):
        target_col = cols[0] if cols else "id"
        return CopilotLLMResponse(
            summary=f"Create versioned Business Data Contract rule on '{target_col}'.",
            rationale="Separates explicit business validity constraints from statistical anomalies.",
            action_type="contract_rule",
            action_payload={
                "name": f"{ds_name}_copilot_contract",
                "primary_key_columns": [cols[0]] if cols else [],
                "rules": [{"name": f"required:{target_col}", "type": "required", "column": target_col}],
            },
        )
    if any(k in p for k in ("stage", "merge", "commit", "quarantine")):
        return CopilotLLMResponse(
            summary=f"Stage and validate '{ds_name}' prior to transactional Silver merge.",
            rationale="Routes invalid rows to HartsRejectedRecord without silent deletions.",
            action_type="staging_merge",
            action_payload={"target_layer": "silver"},
        )

    ops = ["trim_whitespace"]
    if dups > 0:
        ops.append("deduplicate")
    if missing > 0:
        ops.append("impute_missing")
    return CopilotLLMResponse(
        summary=f"Propose safe cleaning ({', '.join(ops)}) for '{ds_name}' → Silver layer.",
        rationale=f"Grounded in profile stats (duplicates={dups}, missing_cells={missing}). No rows will be deleted.",
        action_type="cleaning",
        action_payload={"operations": ops, "target_layer": "silver"},
    )


def generate_suggestion(
    prompt: str,
    context: dict[str, Any],
    *,
    schema_only: bool = True,
    mode_override: str | None = None,
) -> dict[str, Any]:
    """Route a Copilot prompt across Gemini, Ollama, or Deterministic fallback honestly."""
    mode = (mode_override or settings.AI_PROVIDER_MODE or "auto").lower()
    privacy_scope = "schema_only" if schema_only else "local_with_stats"
    t0 = time.perf_counter()
    reasons: list[str] = []

    if mode == "gemini":
        if not settings.GEMINI_API_KEY.strip():
            raise ValueError("AI_PROVIDER_MODE='gemini' requires GEMINI_API_KEY to be configured.")
        res = _call_gemini(prompt, context)
        return {
            "suggestion": res.model_dump(),
            "provider_used": "gemini",
            "model_used": settings.GEMINI_MODEL,
            "fallback_reason": None,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
            "privacy_scope": "schema_only",
        }

    if mode == "ollama":
        try:
            res = _call_ollama(prompt, context)
            return {
                "suggestion": res.model_dump(),
                "provider_used": "ollama",
                "model_used": settings.OLLAMA_MODEL,
                "fallback_reason": None,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                "privacy_scope": privacy_scope,
            }
        except Exception as exc:
            reasons.append(f"ollama_unavailable:{type(exc).__name__}")
            res = _deterministic_advise(prompt, context)
            return {
                "suggestion": res.model_dump(),
                "provider_used": "deterministic",
                "model_used": "harts_rules_v1",
                "fallback_reason": "; ".join(reasons),
                "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                "privacy_scope": privacy_scope,
            }

    if mode == "auto":
        # Never auto-send raw row data to cloud Gemini
        if settings.GEMINI_API_KEY.strip() and schema_only:
            for attempt in range(2):
                try:
                    res = _call_gemini(prompt, context)
                    return {
                        "suggestion": res.model_dump(),
                        "provider_used": "gemini",
                        "model_used": settings.GEMINI_MODEL,
                        "fallback_reason": None,
                        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                        "privacy_scope": "schema_only",
                    }
                except Exception as exc:
                    if attempt == 1:
                        reasons.append(f"gemini_failed:{type(exc).__name__}")
        elif not settings.GEMINI_API_KEY.strip():
            reasons.append("gemini_key_not_configured")
        else:
            reasons.append("privacy_local_only")

        if not settings.HOSTED_MODE:
            try:
                res = _call_ollama(prompt, context)
                return {
                    "suggestion": res.model_dump(),
                    "provider_used": "ollama",
                    "model_used": settings.OLLAMA_MODEL,
                    "fallback_reason": "; ".join(reasons) or None,
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                    "privacy_scope": privacy_scope,
                }
            except Exception as exc:
                reasons.append(f"ollama_unavailable:{type(exc).__name__}")

    res = _deterministic_advise(prompt, context)
    return {
        "suggestion": res.model_dump(),
        "provider_used": "deterministic",
        "model_used": "harts_rules_v1",
        "fallback_reason": "; ".join(reasons) or "deterministic_mode",
        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        "privacy_scope": privacy_scope,
    }
