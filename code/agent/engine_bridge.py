"""Shared bridge to reuse the existing deterministic engine in code/main.py."""

from __future__ import annotations

import importlib.util
from functools import lru_cache
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
ENGINE_PATH = ROOT / "code" / "main.py"
EVALUATOR_PATH = ROOT / "code" / "evaluation" / "main.py"


@lru_cache(maxsize=1)
def get_engine_module() -> Any:
    """Load code/main.py cleanly without colliding with Python stdlib 'code'."""
    spec = importlib.util.spec_from_file_location("campaign_engine", ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load campaign engine from {ENGINE_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@lru_cache(maxsize=1)
def get_evaluator_module() -> Any:
    """Load code/evaluation/main.py cleanly."""
    spec = importlib.util.spec_from_file_location("campaign_evaluator", EVALUATOR_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load evaluator from {EVALUATOR_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@lru_cache(maxsize=1)
def load_dataset_cached() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Load the read-only CSV and SQLite dataset once into memory."""
    engine = get_engine_module()
    requests, data = engine.load()
    # Index campaign briefs by campaign_id
    briefs_by_campaign: dict[str, dict[str, str]] = {}
    briefs_dir = engine.DATA / "campaign_briefs"
    if briefs_dir.exists():
        for md_file in sorted(briefs_dir.glob("*.md")):
            text = md_file.read_text(encoding="utf-8", errors="replace")
            for line in text.splitlines():
                if "Campaign ID" in line and "`" in line:
                    parts = line.split("`")
                    if len(parts) >= 2:
                        cid = parts[1].strip()
                        briefs_by_campaign[cid] = {
                            "file": md_file.name,
                            "content": text,
                        }
                        break
    data["briefs_by_campaign"] = briefs_by_campaign
    return requests, data

