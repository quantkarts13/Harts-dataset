# Orchestrate · Zero-Cost Autonomous Campaign AI Agent Platform

Full-stack, evidence-grounded autonomous campaign AI agent built on top of the preserved deterministic Orchestrate decision engine (`code/main.py`) for **HackerRank Orchestrate December 2026 — Are the Campaigns Working?**.

**Total Required Spend: ₹0 / \$0.00.** Every component (frontend, backend, database, local LLM, machine learning, evaluation, and public demo hosting) works without paid APIs, paid subscriptions, or credit cards.

---

## Architecture & Clear Layer Separation

```text
USER
 │
 ▼
React + Vite Frontend (7 Pages, Recharts)
 │  HTTP / REST
 ▼
FastAPI Backend + SQLite State (code/api/)
 │
 ▼
Autonomous Campaign Agent (code/agent/)
 ├── Request Understanding & Gap-Driven Planner
 ├── Dynamic Tool Registry (8 Pydantic-validated tools)
 ├── Evidence Manager (as_of cutoff, sufficiency checks, citations)
 └── LLM Provider Interface (Mode 1: Local Ollama | Mode 2: Deterministic Fallback)
 │
 ├──► ML Advisory Module (code/ml/, Scikit-learn HistGBR + IsolationForest, advisory only)
 ▼
Preserved Deterministic Decision Engine (code/main.py)  ◄── Enforces all budgets, caps & rules
 │
 ▼
Independent Evaluators (code/evaluation/main.py + agent_evaluation.py)
```

### Explicit Separation of Concerns

1. **Deterministic Business Rules (`code/main.py`)**: Enforces scope eligibility (`eligible == 1`), `as_of` cutoffs, exact `success_event` matching, aggregate scope caps, effective/reported `ad_limits`, `remaining_capacity`, Pillow image-tone checks, secondary metric limits, and signed contribution economics. **Unconstrained LLM or ML output never overrides these rules.**
2. **Statistical Calculations**: Exact outcome rates, cost per confirmed outcome (CPA), secondary numerator/denominator percentages, and two-arm A/B cost + residual budget checks.
3. **Traditional Machine Learning (`code/ml/`)**:
   - **Delivery Efficiency Predictor (`HistGradientBoostingRegressor`)**: Predicts `outcomes_per_dollar` from strictly pre-settlement delivery & creative features. Trained on 1,132 earlier deliveries (`<= 2026-09-29`) and evaluated on 378 future deliveries (`>= 2026-09-30`): **MAE 0.05637** vs Median Baseline **0.06266** (5-fold campaign `GroupKFold` MAE **0.06503** vs **0.06797**).
   - **Funnel Anomaly Detector (`IsolationForest`)**: Flags outlier deliveries (`~4.76%` on holdout).
   - Marked strictly as `advisory_only: true` / `status: "projected"`.
4. **LLM Reasoning (`code/agent/llm_provider.py`)**: Optional local open-source model via **Ollama** (`qwen2.5:3b` recommended) for dynamic tool selection and concise executive summaries, with native tool calling and a controlled JSON adapter.
5. **Agent Orchestration (`code/agent/orchestrator.py`)**: Gap-driven investigation loop with max-iteration/max-tool-call bounds, duplicate-call prevention, error recovery, and structured audit traces persisted in SQLite (`code/data/app_state.sqlite`).

---

## Operating Modes

- **Mode 1: Local AI Mode (`local_ai`)**: Connects to Ollama running locally (`http://localhost:11434`). Uses open-source local models with ₹0 inference cost.
- **Mode 2: Free Hosted / Deterministic Fallback (`free_hosted_deterministic` / `local_deterministic_fallback`)**: Activated automatically when `HOSTED_MODE=true` or when Ollama is unavailable. Uses the transparent gap-driven deterministic planner and engine (`llm_calls = 0`, `model_used = null`) — never fabricates LLM usage.

---

## Quick Start on Windows (One Command)

### 1. Optional Local AI Setup (Ollama)
1. Install Ollama free from [https://ollama.com/](https://ollama.com/).
2. Recommended lightweight model for 8–16 GB RAM computers:
   - **`qwen2.5:3b`** (~1.9 GB, fast CPU/4 GB VRAM, reliable structured JSON & tool calling)
   - Alternatives: `llama3.2:3b` (~2.0 GB) or `qwen2.5:7b` (~4.7 GB, requires 16 GB RAM / 6+ GB VRAM)
3. Pull your chosen model (or run `setup.bat` for guided interactive setup):
   ```powershell
   ollama pull qwen2.5:3b
   ```

### 2. Launch Full-Stack Application
```powershell
start.bat
```
- **Frontend Dashboard:** `http://localhost:5173`
- **Backend API:** `http://localhost:8000`
- **Interactive API Docs (Swagger):** `http://localhost:8000/docs`

On Linux/macOS:
```bash
chmod +x start.sh && ./start.sh
```

---

## Docker Startup (Zero Cost)

```bash
# Start Backend + Frontend (connects to host Ollama if running, or deterministic fallback)
docker compose -f deployment/docker-compose.yml up --build

# Optional: include containerized Ollama service
docker compose -f deployment/docker-compose.yml --profile ollama up --build
```

---

## Zero-Cost Public Hosting (No Credit Card Required)

See [`deployment/DEPLOY.md`](deployment/DEPLOY.md) for complete verified steps, limits, sleep behavior, and persistence caveats:
- **Frontend:** **Cloudflare Pages** (Unlimited static bandwidth, 500 builds/month, commercial use allowed, no credit card). Alternative: Netlify Free (300 credits/month) or GitHub Pages.
- **Backend:** **Render Free Tier** (750 instance hrs/month, 512 MB RAM, 0.1 vCPU, 5 GB bandwidth/month, no credit card; sleeps after 15 min inactivity with 30–60s cold start; ephemeral disk so SQLite run history resets on restart/redeploy; runs Mode 2 Deterministic Fallback).

---

## Challenge Scoring, Evaluation & Testing

Keep the original `dataset/` intact. From the repository root:

```powershell
# 1. Run all unit, regression, agent, ML, and API integration tests
python -m unittest discover -s code/tests -v

# 2. Regenerate the 500-request output.csv via the deterministic engine
python code/main.py

# 3. Run the 500-case independent evaluator (writes code/evaluation/evaluation.md)
python code/evaluation/main.py

# 4. Run the autonomous agent evaluator checks (A-J) & ML validation
python code/evaluation/agent_evaluation.py
```

---

## Frontend Pages

1. **Main Dashboard (`/`)** — Live request/allocation totals, budget breakdown, agent runs, evaluator score, and active operating mode.
2. **Campaign Analysis (`/analysis`)** — Select any of the 500 scored cases or submit a custom campaign request, run the autonomous agent (sync or background polling), and inspect allocations, missing info, alternatives, evidence citations, ML advisory, and rationale.
3. **Agent Activity (`/activity`)** — View execution history, step-by-step tool calls, inputs, retrieved evidence IDs, durations, errors, termination reason, and all 8 registered tools.
4. **Campaign Performance (`/performance`)** — Historical spend, confirmed outcomes, CPA, supported ROAS (strictly where outcome values exist), monthly trends, and platform comparisons.
5. **Experiment Analysis (`/experiments`)** — Recorded A/B comparisons (`completed`, `pending`, `failed_constraint`) and proposed isolated A/B tests with budget feasibility.
6. **Evaluation (`/evaluation`)** — Live independent evaluator dashboard (500 cases, 37/37 reference matches, 2/2 priced tests, agent checks A–J, ML temporal holdout & GroupKFold metrics).
7. **Settings (`/settings`)** — Configure backend API URL, Ollama URL, model selection, operating mode, and iteration/tool-call limits.
