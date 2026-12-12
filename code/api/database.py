"""SQLite persistence layer for agent runs, tool traces, settings, and evaluations."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = ROOT / "code" / "data" / "app_state.sqlite"


def get_db_path() -> Path:
    custom = os.getenv("APP_DB_PATH")
    return Path(custom) if custom else DEFAULT_DB_PATH


@contextmanager
def db_conn(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    with db_conn(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS agent_runs (
                run_id TEXT PRIMARY KEY,
                case_id TEXT NOT NULL,
                campaign_id TEXT NOT NULL,
                request_hash TEXT,
                request_json TEXT NOT NULL,
                status TEXT NOT NULL,
                operating_mode TEXT,
                provider TEXT,
                model_used TEXT,
                llm_calls INTEGER DEFAULT 0,
                prompt_tokens INTEGER DEFAULT 0,
                completion_tokens INTEGER DEFAULT 0,
                iterations INTEGER DEFAULT 0,
                tool_calls_count INTEGER DEFAULT 0,
                termination_reason TEXT,
                duration_ms REAL DEFAULT 0.0,
                result_json TEXT,
                evaluation_json TEXT,
                error TEXT,
                created_at TEXT NOT NULL,
                completed_at TEXT
            );

            CREATE TABLE IF NOT EXISTS tool_executions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                iteration INTEGER NOT NULL,
                tool_name TEXT NOT NULL,
                selection_source TEXT,
                concise_reason TEXT,
                arguments_json TEXT NOT NULL,
                status TEXT NOT NULL,
                duration_ms REAL NOT NULL,
                summary TEXT,
                evidence_ids_json TEXT,
                output_json TEXT,
                error TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (run_id) REFERENCES agent_runs(run_id)
            );

            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS evaluation_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                snapshot_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_settings(db_path: Path | None = None) -> dict[str, Any]:
    defaults: dict[str, Any] = {
        "llm_provider": os.getenv("LLM_PROVIDER", "ollama"),
        "ollama_base_url": os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
        "ollama_model": os.getenv("OLLAMA_MODEL", "qwen2.5:3b"),
        "operating_mode": os.getenv("AGENT_OPERATING_MODE", "auto"),
        "max_tool_calls": int(os.getenv("MAX_TOOL_CALLS", "10")),
        "max_iterations": int(os.getenv("MAX_ITERATIONS", "8")),
        "request_timeout_seconds": int(os.getenv("OLLAMA_TIMEOUT_SECONDS", "30")),
    }
    with db_conn(db_path) as conn:
        rows = conn.execute("SELECT key, value_json FROM app_settings").fetchall()
        for row in rows:
            try:
                defaults[row["key"]] = json.loads(row["value_json"])
            except json.JSONDecodeError:
                pass
    return defaults


def save_settings(updates: dict[str, Any], db_path: Path | None = None) -> dict[str, Any]:
    now = _now_iso()
    allowed_keys = {
        "llm_provider",
        "ollama_base_url",
        "ollama_model",
        "operating_mode",
        "max_tool_calls",
        "max_iterations",
        "request_timeout_seconds",
    }
    with db_conn(db_path) as conn:
        for key, value in updates.items():
            if key in allowed_keys and value is not None:
                conn.execute(
                    """
                    INSERT INTO app_settings (key, value_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at
                    """,
                    (key, json.dumps(value), now),
                )
    return load_settings(db_path)


def find_inflight_run(request_hash: str, db_path: Path | None = None) -> dict[str, Any] | None:
    with db_conn(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM agent_runs WHERE request_hash = ? AND status IN ('queued', 'running') ORDER BY created_at DESC LIMIT 1",
            (request_hash,),
        ).fetchone()
        return dict(row) if row else None


def create_run_record(
    *,
    run_id: str,
    case_id: str,
    campaign_id: str,
    request_hash: str,
    request_payload: dict[str, Any],
    status: str = "queued",
    db_path: Path | None = None,
) -> None:
    with db_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO agent_runs (
                run_id, case_id, campaign_id, request_hash, request_json, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                case_id,
                campaign_id,
                request_hash,
                json.dumps(request_payload, ensure_ascii=False),
                status,
                _now_iso(),
            ),
        )


def update_run_status(
    run_id: str,
    *,
    status: str,
    error: str | None = None,
    db_path: Path | None = None,
) -> None:
    with db_conn(db_path) as conn:
        conn.execute(
            "UPDATE agent_runs SET status = ?, error = ?, completed_at = ? WHERE run_id = ?",
            (
                status,
                error,
                _now_iso() if status in {"completed", "failed"} else None,
                run_id,
            ),
        )


def save_completed_run(result_dict: dict[str, Any], db_path: Path | None = None) -> None:
    now = _now_iso()
    run_id = result_dict["run_id"]
    with db_conn(db_path) as conn:
        conn.execute(
            """
            UPDATE agent_runs SET
                case_id = ?,
                campaign_id = ?,
                status = ?,
                operating_mode = ?,
                provider = ?,
                model_used = ?,
                llm_calls = ?,
                prompt_tokens = ?,
                completion_tokens = ?,
                iterations = ?,
                tool_calls_count = ?,
                termination_reason = ?,
                duration_ms = ?,
                result_json = ?,
                evaluation_json = ?,
                completed_at = ?
            WHERE run_id = ?
            """,
            (
                result_dict["case_id"],
                result_dict["campaign_id"],
                result_dict["status"],
                result_dict["operating_mode"],
                result_dict["provider"],
                result_dict.get("model_used"),
                result_dict.get("llm_calls", 0),
                result_dict.get("prompt_tokens", 0),
                result_dict.get("completion_tokens", 0),
                result_dict.get("iterations", 0),
                result_dict.get("tool_calls_count", 0),
                result_dict.get("termination_reason"),
                result_dict.get("duration_ms", 0.0),
                json.dumps(result_dict, ensure_ascii=False),
                json.dumps(result_dict.get("evaluation", {}), ensure_ascii=False),
                now,
                run_id,
            ),
        )
        conn.execute("DELETE FROM tool_executions WHERE run_id = ?", (run_id,))
        for step in result_dict.get("steps", []):
            rec = step.get("tool_record", {})
            conn.execute(
                """
                INSERT INTO tool_executions (
                    run_id, iteration, tool_name, selection_source, concise_reason,
                    arguments_json, status, duration_ms, summary, evidence_ids_json,
                    output_json, error, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    step.get("iteration", 0),
                    step.get("selected_tool", ""),
                    step.get("selection_source"),
                    step.get("concise_reason"),
                    json.dumps(rec.get("arguments", {}), ensure_ascii=False),
                    rec.get("status", "success"),
                    float(rec.get("duration_ms", 0.0)),
                    rec.get("summary", ""),
                    json.dumps(rec.get("evidence_ids", []), ensure_ascii=False),
                    json.dumps(rec.get("output", {}), ensure_ascii=False),
                    rec.get("error"),
                    now,
                ),
            )


def list_runs(limit: int = 50, db_path: Path | None = None) -> list[dict[str, Any]]:
    with db_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT run_id, case_id, campaign_id, status, operating_mode, provider, model_used,
                   llm_calls, prompt_tokens, completion_tokens, iterations, tool_calls_count,
                   termination_reason, duration_ms, error, created_at, completed_at
            FROM agent_runs
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_run(run_id: str, db_path: Path | None = None) -> dict[str, Any] | None:
    with db_conn(db_path) as conn:
        row = conn.execute("SELECT * FROM agent_runs WHERE run_id = ?", (run_id,)).fetchone()
        if not row:
            return None
        item = dict(row)
        item["request"] = json.loads(item.pop("request_json") or "{}")
        item["result"] = json.loads(item.pop("result_json") or "null")
        item["evaluation"] = json.loads(item.pop("evaluation_json") or "null")
        return item


def get_run_trace(run_id: str, db_path: Path | None = None) -> list[dict[str, Any]]:
    with db_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM tool_executions WHERE run_id = ? ORDER BY iteration ASC, id ASC",
            (run_id,),
        ).fetchall()
        traces = []
        for r in rows:
            d = dict(r)
            d["arguments"] = json.loads(d.pop("arguments_json") or "{}")
            d["evidence_ids"] = json.loads(d.pop("evidence_ids_json") or "[]")
            d["output"] = json.loads(d.pop("output_json") or "{}")
            traces.append(d)
        return traces


def count_runs(db_path: Path | None = None) -> int:
    with db_conn(db_path) as conn:
        row = conn.execute("SELECT COUNT(*) AS c FROM agent_runs").fetchone()
        return int(row["c"]) if row else 0


def save_evaluation_snapshot(snapshot: dict[str, Any], db_path: Path | None = None) -> None:
    with db_conn(db_path) as conn:
        conn.execute(
            "INSERT INTO evaluation_snapshots (snapshot_json, created_at) VALUES (?, ?)",
            (json.dumps(snapshot, ensure_ascii=False), _now_iso()),
        )


def get_latest_evaluation_snapshot(db_path: Path | None = None) -> dict[str, Any] | None:
    with db_conn(db_path) as conn:
        row = conn.execute(
            "SELECT snapshot_json, created_at FROM evaluation_snapshots ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if not row:
            return None
        payload = json.loads(row["snapshot_json"])
        payload["snapshot_created_at"] = row["created_at"]
        return payload

