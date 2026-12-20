# Harts Dataset

**Local-First AI Data Engineering, Medallion Lakehouse & Analytical Warehouse Platform**

> **"AI recommends. Deterministic engines execute. Humans govern."**

Harts Dataset is an open-source, multi-tenant, local-first data engineering platform designed to ingest, profile, validate, fingerprint, stage, merge, govern, and analyze structured datasets on your own machine—with explicit adapter boundaries for distributed engines and cloud deployment.

---

## Core Capabilities

- **Change Intelligence Engine** (`backend/app/services/harts_change_intelligence.py`): Canonical serialization, deterministic SHA-256 content fingerprints, null/whitespace/float-int normalization, insert/update/delete/duplicate detection, schema-drift analysis, watermarks, and persisted change manifests.
- **Business Data Contract Engine** (`backend/app/services/harts_contracts.py`): Versioned rules (`required`, `unique`, `allowed_values`, `numeric_range`, `cross_column_gte`, `variation_threshold`) that separate business-invalid records from statistical anomalies and metric review warnings.
- **Transaction, Merge & Rejection Engine** (`backend/app/services/harts_transaction.py`): Staging batches, idempotency keys, row-level rejected-record provenance (`HartsRejectedRecord`), atomic temp-swap Parquet merge, immutable commit ledger (`HartsExecutionCommit`, explicitly recording `acid_guarantees: false` for plain Parquet), and rollback recovery.
- **Deterministic DAG Execution Engine** (`backend/app/services/harts_execution.py`): Topological sort with cycle detection (Kahn's algorithm), dependency failure propagation, idempotent replay, bounded retries with exponential backoff, per-node checkpointing, cancellation, and resume.
- **AI Intelligence & Human Governance** (`backend/app/services/harts_ai_governance.py`): Grounded transformation recommendations, strict `LOW` / `MEDIUM` / `HIGH` risk classification, immutable SHA-256 `plan_hash` approval binding, and automatic `invalidated_stale` blocking if the underlying dataset version or contract changes.
- **Medallion Lakehouse & Analytical SQL Warehouse** (`backend/app/services/harts_lakehouse.py`): Bronze / Silver / Gold versioned Parquet storage (`pyarrow`), SHA-256 raw file snapshots, encrypted connector credentials, EDA profiling, 8-dimension data quality scoring, `IsolationForest` security scanning with quarantine (never auto-deletes), PII detection/masking, multi-dataset joins, Star Schema publishing, read-only DuckDB `SELECT` SQL workspace (blocks DDL/DML), snapshot rollback, and CSV/Excel/JSON/Parquet export.
- **21-Agent Central Orchestrator** (`backend/app/services/harts_agents.py`): Coordinates 21 specialized agents (`discovery`, `ingestion`, `profiling`, `data_quality`, `security`, `cleaning`, `transformation`, `integration`, `storage`, `pipeline`, `analytics`, `monitoring`, `governance`, `reporting`, `privacy`, `mlops`, `finops`, `recovery`, `ai_governance`, `lakehouse_architect`, `warehouse`) with approval gates and an AI Governance audit.
- **Infrastructure-Agnostic Adapters** (`backend/app/services/harts_adapters.py`): Live-probed capability discovery at `GET /api/v1/harts/runtime/capabilities`, including explicit adapter contracts for ELT engines (`HartsLocalELTEngine` active; unverified external "ELT Funnel" clearly marked `interface_only`), compute, storage, brokers, MLOps, and AI providers.

---

## Architecture

```text
+-------------------------------------------------------------------+
| Presentation Layer (React 18 + TypeScript + Vite + Recharts)      |
| Overview | Control Plane | Sources | Explorer & EDA | Quality/PII |
| Clean & Pipelines | Lakehouse & DuckDB SQL | Catalog | 21-Agent   |
+-------------------------------------------------------------------+
                              | REST (/api/v1/harts/*)
+-------------------------------------------------------------------+
| Control Plane (FastAPI + JWT Auth + Org RBAC + Tenant Isolation)  |
| backend/app/api/harts.py  +  backend/app/api/harts_platform.py    |
+-------------------------------------------------------------------+
                              |
+-------------------------------------------------------------------+
| Intelligence, Governance & Execution Engines                      |
| Change Intelligence | Business Contracts | AI Governance          |
| DAG Execution Engine | Transaction / Merge / Rejection Engine     |
+-------------------------------------------------------------------+
                              |
+-------------------------------------------------------------------+
| Compute & Storage (Local-First, Open Standards)                   |
| DuckDB + PyArrow + Versioned Bronze/Silver/Gold Parquet           |
| Optional Docker/Adapter Layers: PostGIS, Redis, RabbitMQ, MLflow  |
+-------------------------------------------------------------------+
```

Detailed ADRs and design documents live under [`docs/architecture/`](docs/architecture/):
- [`CURRENT_STATE.md`](docs/architecture/CURRENT_STATE.md)
- [`TARGET_ARCHITECTURE.md`](docs/architecture/TARGET_ARCHITECTURE.md)
- [`IMPLEMENTATION_PLAN.md`](docs/architecture/IMPLEMENTATION_PLAN.md)
- [`DECISIONS.md`](docs/architecture/DECISIONS.md)

---

## Quick Start (Local-First)

### Option 1: Windows One-Command Startup (No Docker Required)

```powershell
.\scripts\start-local.bat
```

Stop both servers:

```powershell
.\scripts\stop-local.bat
```

### Option 2: Python Virtual Environment (`.venv`)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r backend\requirements.txt

# Optional data-engineering ecosystem packages
python -m pip install polars pyspark deltalake pyiceberg celery kombu mlflow

# Migrate and start backend
python -m alembic -c backend\alembic.ini upgrade head
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

In a second terminal:

```powershell
npm --prefix frontend run dev
```

### Option 3: Docker Compose (Core + Optional Profiles)

```powershell
# Core stack: PostgreSQL+PostGIS, Redis, Backend, Frontend
docker compose -f deployment/docker-compose.local.yml up --build

# Include optional RabbitMQ (workers) and MLflow (mlops)
docker compose -f deployment/docker-compose.local.yml --profile workers --profile mlops up --build
```

Copy [`deployment/.env.example`](deployment/.env.example) to `.env` before customizing credentials. See [`docs/LOCAL_SETUP.md`](docs/LOCAL_SETUP.md) for resource baselines and full details.

### Application URLs

- **Web UI:** `http://localhost:5173`
- **Harts Control Plane:** `http://localhost:5173/app/harts/platform`
- **Harts Lakehouse Overview:** `http://localhost:5173/app/harts/overview`
- **OpenAPI / Swagger Docs:** `http://127.0.0.1:8000/docs`
- **Runtime Capability Probe:** `http://127.0.0.1:8000/api/v1/harts/runtime/capabilities`

---

## Frontend Workspaces

| Route | Workspace |
| --- | --- |
| `/app/harts/overview` | Medallion Layer Distribution, Monitoring Alerts, FinOps Estimates, Quick-Add Modal |
| `/app/harts/platform` | Change Intelligence, Business Contracts, Staging/Merge/Rejects, AI & Approval Center, DAG Monitor, Runtime Capabilities |
| `/app/harts/sources` | File Upload, Folder Ingestion, Encrypted DB/API Connectors & Schema Discovery |
| `/app/harts/explorer` | Schema Preview, EDA Statistical Profiling, Recharts Distributions, CSV/Excel/JSON/Parquet Export |
| `/app/harts/quality-security` | 8-Dimension Quality Center, `IsolationForest` Security Quarantine, PII Detection & Masking |
| `/app/harts/workbench` | Data Cleaning (before/after), Multi-Dataset Joins, Executable Medallion Pipelines |
| `/app/harts/lakehouse` | Bronze/Silver/Gold Snapshots, Version Rollback, Star-Schema Warehouse & DuckDB SQL Workspace |
| `/app/harts/governance` | Enterprise Data Catalog, Lineage Graph, Lifecycle Governance Policies |
| `/app/harts/ai-workspace` | 21-Agent Central Orchestrator with Approval Gate & AI Governance Audit |

Every Harts workspace includes the **`+` Quick-Add modal** (`frontend/src/components/harts/HartsAddDatasetModal.tsx`) for adding single/multiple files, entire local dataset folders, or database connections.

---

## Demo Dataset Generator (Amazon-Level Showcase)

Generate a deterministic multi-table e-commerce dataset (kept out of git via `.gitignore`) with duplicates, nulls, whitespace/casing issues, contract violations, extreme B2B spikes, PII, and an incremental v2 snapshot with schema drift:

```powershell
python scripts/generate_amazon_demo_dataset.py
```

Outputs to `demo_data/amazon_showcase/`:
- `orders_v1_bronze.csv` (2,500 rows × 17 cols)
- `orders_v2_incremental.csv` (2,500 rows × 18 cols — inserts, updates, deletes, + `fulfillment_center` column)
- `customers.csv` (600 rows × 6 cols)
- `products_catalog.csv` (120 rows × 7 cols)
- `amazon_orders_contract.json` & `DEMO_SCRIPT.md`

---

## Key REST API Endpoints (`/api/v1/harts/*`)

- **Overview & Runtime:** `GET /overview`, `GET /runtime/capabilities`, `GET /connectors`
- **Sources & Ingestion:** `GET/POST /sources`, `POST /sources/{id}/test`, `POST /sources/{id}/ingest`, `POST /datasets/upload`
- **Lakehouse & Warehouse:** `GET /datasets`, `GET /datasets/{id}/preview`, `GET /datasets/{id}/export`, `POST /datasets/{id}/rollback`, `GET /warehouse/tables`, `POST /warehouse/publish`, `POST /warehouse/query`
- **Profiling, Quality, Security & Privacy:** `POST /datasets/{id}/profile`, `POST /datasets/{id}/quality`, `POST /datasets/{id}/security-scan`, `POST /datasets/{id}/privacy-scan`, `POST /quarantine/{id}/resolve`
- **Change Intelligence & Contracts:** `GET/POST /change-manifests`, `GET/POST /contracts`
- **Transactions, Merge & Rejects:** `GET/POST /staging/batches`, `POST /staging/batches/{id}/merge`, `GET /commits`, `POST /commits/{id}/rollback`, `GET /rejected-records`, `POST /rejected-records/{id}/resolve`
- **DAG Execution:** `POST /dags/execute`, `GET /dags/runs`, `POST /dags/runs/{id}/cancel`
- **AI Recommendations & Approvals:** `GET /datasets/{id}/recommendations`, `GET/POST /approvals`, `POST /approvals/{id}/decide`, `POST /approvals/{id}/execute`
- **21-Agent Orchestrator:** `GET /agents/catalog`, `POST /orchestrate`, `GET /orchestrate/runs`, `POST /orchestrate/runs/{id}/approve`

All routes enforce JWT authentication, organization RBAC, and backend tenant isolation.

---

## Vercel Frontend Deployment

[`frontend/vercel.json`](frontend/vercel.json) is configured for Vite SPA routing.
1. Import this repository in Vercel with **Root Directory** set to `frontend`.
2. Configure `VITE_API_BASE_URL` to point to your reachable FastAPI backend URL.
3. Local DuckDB/Parquet processing stays on your local or self-hosted runtime—the browser frontend never accesses the filesystem directly.

---

## Testing & Verification

```powershell
# Backend API, Lakehouse, Platform Engines & Tenant Isolation tests
python -m unittest discover -s backend/app/tests -v

# Frontend TypeScript check & production build
.\frontend\node_modules\.bin\tsc -p frontend/tsconfig.json --noEmit
npm --prefix frontend run build
```

Latest verified results:
- `backend/app/tests`: **11/11 passed**
- `tsc --noEmit` & `vite build`: **0 errors** (`2072` modules transformed)

---

## Honest Capability Status

| Capability | Status |
| --- | --- |
| Change Intelligence Engine | **IMPLEMENTED AND TESTED** |
| Business Data Contract Engine | **IMPLEMENTED AND TESTED** |
| Transaction, Merge & Rejection Engine | **IMPLEMENTED AND TESTED** (`acid_guarantees: false` on plain Parquet) |
| Deterministic DAG Execution Engine | **IMPLEMENTED AND TESTED** |
| AI Governance & Stale-Approval Invalidation | **IMPLEMENTED AND TESTED** |
| Medallion Parquet Lakehouse & DuckDB SQL | **IMPLEMENTED AND TESTED** |
| Multi-Tenant RBAC & Isolation | **IMPLEMENTED AND TESTED** |
| Frontend Workspaces & Quick-Add Modal | **IMPLEMENTED AND TESTED** |
| Apache Spark / Delta Lake / Iceberg / Polars | **ADAPTER / OPTIONAL** (installable in `.venv`; not yet wired into live distributed jobs) |
| Celery / RabbitMQ / MLflow | **ADAPTER / COMPOSE PROFILE** (`--profile workers --profile mlops`) |
| ELT Funnel | **INTERFACE ONLY** (no verified open-source Python package found; `HartsLocalELTEngine` active) |
| Ollama Local AI | **OPTIONAL** (transparent deterministic advisory fallback when offline) |
| Vercel Deployment | **CONFIG READY** (`frontend/vercel.json`; requires manual Vercel import) |

---

## Security Notes

- Database credentials are encrypted server-side and never returned by API responses.
- Plain-Parquet commits explicitly report `acid_guarantees: false` (atomic temp-file swap + SHA-256 commit ledger only).
- Destructive SQL (`DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`, etc.) is rejected by the DuckDB warehouse query workspace.
- High-risk operations require explicit human approval bound to an immutable SHA-256 `plan_hash` and dataset version.
- Never commit `.env` files, secrets, `demo_data/`, or `backend/lakehouse/`.
