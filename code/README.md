# Solution Code (`code/`)

This directory contains the preserved deterministic campaign decision engine, the upgraded autonomous AI agent platform, FastAPI backend, Scikit-learn advisory ML pipeline, independent evaluators, and regression/integration test suite.

## Structure

- `main.py` — Preserved deterministic campaign decision engine (`python code/main.py` generates root `output.csv` and `code/traces/scored_run.jsonl`).
- `agent/` — Autonomous agent orchestrator (`orchestrator.py`), gap-driven planner (`planner.py`), tool registry (`tool_registry.py`), evidence manager (`evidence_manager.py`), Ollama + deterministic fallback provider (`llm_provider.py`), and 8 modular tools (`tools/`).
- `api/` — FastAPI REST server (`main.py`), SQLite application persistence (`database.py`), domain services (`services/campaign_service.py`), and routes (`routes/`).
- `ml/` — Leakage-free Scikit-learn pipeline (`training/train_models.py`, `predictor.py`, `evaluation/evaluate_models.py`, saved artifacts in `models/`).
- `evaluation/` — Independent 500-case evaluator (`main.py` -> `evaluation.md`), agent/ML evaluator (`agent_evaluation.py`), and `usage_report.md`.
- `tests/` — Original 15 deterministic engine tests (`test_campaign_engine.py`) + new autonomous agent, API, DB, ML, and evaluator tests (`test_autonomous_agent_platform.py`).

## Commands (from repository root)

```powershell
python -m unittest discover -s code/tests -v
python code/main.py
python code/evaluation/main.py
python code/evaluation/agent_evaluation.py
python -m uvicorn main:app --app-dir code/api --host 127.0.0.1 --port 8000
```
