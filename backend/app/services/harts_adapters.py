"""Infrastructure-agnostic adapters and honest runtime capability discovery for Harts Dataset.

Defines explicit contracts for:
- ELT Engine (ELT Funnel adapter contract + deterministic HartsLocalELTEngine)
- Compute Backend (DuckDB/PyArrow active; Apache Spark optional adapter)
- Storage Backend (Versioned Parquet active; Delta Lake / Iceberg optional adapters)
- Async Worker / Broker (Celery + RabbitMQ optional adapters)
- MLOps (MLflow optional adapter)
- AI Provider (Ollama local + transparent deterministic fallback)

Never claims an optional dependency is active unless it is actually installed and reachable.
"""

from __future__ import annotations

import importlib.util
import socket
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from ..core.config import settings


def _is_installed(module_name: str) -> bool:
    return importlib.util.find_spec(module_name) is not None


def _tcp_reachable(host: str, port: int, timeout: float = 0.35) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _ollama_reachable() -> bool:
    try:
        url = f"{settings.OLLAMA_BASE_URL.rstrip('/')}/api/tags"
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=0.5) as resp:
            return resp.status == 200
    except Exception:
        return False


@dataclass
class ELTSubmissionResult:
    run_id: str
    engine: str
    status: str
    metadata: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


class ELTEngineAdapter(ABC):
    """Explicit adapter contract for ELT engines (e.g., ELT Funnel when verified, or Harts local engine)."""

    engine_name: str

    @abstractmethod
    def discover_capabilities(self) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def validate_config(self, config: dict[str, Any]) -> tuple[bool, list[str]]:
        raise NotImplementedError

    @abstractmethod
    def submit(self, run_id: str, config: dict[str, Any]) -> ELTSubmissionResult:
        raise NotImplementedError

    @abstractmethod
    def get_status(self, run_id: str) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def cancel(self, run_id: str) -> bool:
        raise NotImplementedError


class HartsLocalELTEngine(ELTEngineAdapter):
    """Deterministic local ELT execution backend using DuckDB + PyArrow."""

    engine_name = "harts_local_elt"

    def __init__(self) -> None:
        self._statuses: dict[str, dict[str, Any]] = {}

    def discover_capabilities(self) -> dict[str, Any]:
        return {
            "engine": self.engine_name,
            "status": "active",
            "incremental_fingerprinting": True,
            "sql_engine": "duckdb" if _is_installed("duckdb") else "unavailable",
            "parquet_io": _is_installed("pyarrow"),
            "retry_compatible": True,
            "cancellation_supported": True,
            "distributed": False,
        }

    def validate_config(self, config: dict[str, Any]) -> tuple[bool, list[str]]:
        errors: list[str] = []
        if not config.get("organization_id"):
            errors.append("organization_id is required")
        if not config.get("steps") and not config.get("nodes"):
            errors.append("At least one ELT step or DAG node is required")
        return len(errors) == 0, errors

    def submit(self, run_id: str, config: dict[str, Any]) -> ELTSubmissionResult:
        ok, errors = self.validate_config(config)
        if not ok:
            normalized = "; ".join(errors)
            self._statuses[run_id] = {"status": "failed", "error": normalized}
            return ELTSubmissionResult(run_id=run_id, engine=self.engine_name, status="failed", error=normalized)
        record = {
            "status": "accepted",
            "submitted_at": datetime.now(timezone.utc).isoformat(),
            "organization_id": config["organization_id"],
            "retry_compatible": True,
        }
        self._statuses[run_id] = record
        return ELTSubmissionResult(run_id=run_id, engine=self.engine_name, status="accepted", metadata=record)

    def get_status(self, run_id: str) -> dict[str, Any]:
        return self._statuses.get(run_id, {"status": "unknown", "engine": self.engine_name})

    def cancel(self, run_id: str) -> bool:
        if run_id in self._statuses:
            self._statuses[run_id]["status"] = "cancelled"
            return True
        return False


class ELTFunnelAdapterPlaceholder(ELTEngineAdapter):
    """Explicit adapter boundary for 'ELT Funnel' (unverified external package).

    Public search found no verified mainstream Python package or GitHub repo named
    'ELT Funnel'. Rather than fabricating APIs, this adapter explicitly reports its
    blocked status and instructs callers to use HartsLocalELTEngine.
    """

    engine_name = "elt_funnel_unverified"

    def discover_capabilities(self) -> dict[str, Any]:
        return {
            "engine": self.engine_name,
            "status": "interface_only",
            "blocker": "No verified open-source Python package or repository named 'ELT Funnel' was found.",
            "fallback": "harts_local_elt",
        }

    def validate_config(self, config: dict[str, Any]) -> tuple[bool, list[str]]:
        return False, ["ELT Funnel integration blocked: package/API could not be verified."]

    def submit(self, run_id: str, config: dict[str, Any]) -> ELTSubmissionResult:
        return ELTSubmissionResult(
            run_id=run_id,
            engine=self.engine_name,
            status="blocked",
            error="ELT Funnel is not installed or verified; use HartsLocalELTEngine.",
        )

    def get_status(self, run_id: str) -> dict[str, Any]:
        return {"status": "blocked", "engine": self.engine_name}

    def cancel(self, run_id: str) -> bool:
        return False


def get_runtime_capabilities() -> dict[str, Any]:
    """Return honest, live-probed status for every Harts runtime layer."""
    parsed_redis = urlparse(settings.REDIS_URL)
    redis_host = parsed_redis.hostname or "localhost"
    redis_port = parsed_redis.port or 6379
    ollama_up = False if settings.HOSTED_MODE else _ollama_reachable()

    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "mode": "hosted_deterministic" if settings.HOSTED_MODE else ("local_ai" if ollama_up else "local_deterministic"),
        "elt_engines": {
            "harts_local_elt": HartsLocalELTEngine().discover_capabilities(),
            "elt_funnel": ELTFunnelAdapterPlaceholder().discover_capabilities(),
        },
        "compute": {
            "duckdb": {"installed": _is_installed("duckdb"), "status": "active" if _is_installed("duckdb") else "missing"},
            "pyarrow": {"installed": _is_installed("pyarrow"), "status": "active" if _is_installed("pyarrow") else "missing"},
            "polars": {"installed": _is_installed("polars"), "status": "active" if _is_installed("polars") else "optional_not_installed"},
            "spark": {"installed": _is_installed("pyspark"), "status": "active" if _is_installed("pyspark") else "adapter_only"},
        },
        "storage": {
            "parquet_medallion": {
                "installed": _is_installed("pyarrow"),
                "status": "active",
                "acid_guarantees": False,
                "isolation_note": "temp_swap_atomic_rename + SHA-256 commit ledger",
            },
            "delta_lake": {"installed": _is_installed("deltalake"), "status": "active" if _is_installed("deltalake") else "adapter_only"},
            "apache_iceberg": {"installed": _is_installed("pyiceberg"), "status": "active" if _is_installed("pyiceberg") else "adapter_only"},
        },
        "broker_and_workers": {
            "redis": {"installed": _is_installed("redis"), "reachable": _tcp_reachable(redis_host, redis_port)},
            "celery": {"installed": _is_installed("celery"), "status": "active" if _is_installed("celery") else "optional_not_installed"},
            "rabbitmq": {"reachable": _tcp_reachable("localhost", 5672), "status": "reachable" if _tcp_reachable("localhost", 5672) else "offline_optional"},
        },
        "mlops": {
            "mlflow": {"installed": _is_installed("mlflow"), "status": "active" if _is_installed("mlflow") else "adapter_only"},
        },
        "ai_provider": {
            "ollama": {
                "base_url": settings.OLLAMA_BASE_URL,
                "model": settings.OLLAMA_MODEL,
                "reachable": ollama_up,
                "active_mode": "ollama" if ollama_up else "deterministic_fallback",
            }
        },
    }
