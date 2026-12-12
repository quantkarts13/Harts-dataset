"""Health, model discovery, and runtime settings endpoints."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from fastapi import APIRouter

CODE_DIR = Path(__file__).resolve().parents[2]
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from agent.engine_bridge import load_dataset_cached
from agent.llm_provider import OllamaProvider, resolve_provider
from agent.schemas import AgentSettingsConfig
from api.database import load_settings, save_settings
from api.schemas.models import SettingsUpdateRequest
from ml.predictor import get_ml_metadata


router = APIRouter(prefix="/api", tags=["System & Settings"])


RECOMMENDED_OLLAMA_MODELS = [
    {
        "name": "qwen2.5:3b",
        "size_approx": "1.9 GB",
        "min_ram_gb": 8,
        "recommended_for": "Default lightweight model (fast CPU/4GB VRAM, reliable JSON & tool selection)",
        "pull_command": "ollama pull qwen2.5:3b",
    },
    {
        "name": "llama3.2:3b",
        "size_approx": "2.0 GB",
        "min_ram_gb": 8,
        "recommended_for": "Alternative compact reasoning model for 8-16 GB RAM laptops",
        "pull_command": "ollama pull llama3.2:3b",
    },
    {
        "name": "qwen2.5:7b",
        "size_approx": "4.7 GB",
        "min_ram_gb": 16,
        "recommended_for": "Higher reasoning quality when 16+ GB RAM or 6+ GB VRAM is free",
        "pull_command": "ollama pull qwen2.5:7b",
    },
]


@router.get("/health")
def health_check() -> dict[str, Any]:
    requests, data = load_dataset_cached()
    settings = AgentSettingsConfig(**load_settings())
    _, operating_mode, provider_health = resolve_provider(settings)
    ml_meta = get_ml_metadata()
    return {
        "status": "ok",
        "dataset_loaded": True,
        "scored_requests_count": len(requests),
        "ads_count": len(data.get("ads", {})),
        "operating_mode": operating_mode,
        "ollama": provider_health,
        "ml_available": ml_meta.get("available", False),
    }


@router.get("/models")
def list_models() -> dict[str, Any]:
    settings = AgentSettingsConfig(**load_settings())
    ollama = OllamaProvider(
        base_url=settings.ollama_base_url,
        model=settings.ollama_model,
        timeout_seconds=settings.request_timeout_seconds,
    )
    ollama_health = ollama.health()
    return {
        "configured_provider": settings.llm_provider,
        "configured_model": settings.ollama_model,
        "ollama_base_url": settings.ollama_base_url,
        "ollama_status": ollama_health,
        "installed_models": ollama_health.get("installed_models", []),
        "recommended_models": RECOMMENDED_OLLAMA_MODELS,
        "ml_models": get_ml_metadata(),
    }


@router.get("/settings")
def get_settings() -> dict[str, Any]:
    settings = AgentSettingsConfig(**load_settings())
    _, operating_mode, provider_health = resolve_provider(settings)
    return {
        **settings.model_dump(),
        "resolved_operating_mode": operating_mode,
        "ollama_reachable": provider_health.get("reachable", False),
        "model_available": provider_health.get("model_available", False),
    }


@router.post("/settings")
def update_settings(payload: SettingsUpdateRequest) -> dict[str, Any]:
    updated = save_settings(payload.model_dump(exclude_none=True))
    settings = AgentSettingsConfig(**updated)
    _, operating_mode, provider_health = resolve_provider(settings)
    return {
        **settings.model_dump(),
        "resolved_operating_mode": operating_mode,
        "ollama_reachable": provider_health.get("reachable", False),
        "model_available": provider_health.get("model_available", False),
    }

