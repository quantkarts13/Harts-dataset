<div align="center">

# Harts Dataset

**A Local-First AI Data Engineering, Medallion Lakehouse & Analytical Warehouse Platform**

*"AI recommends. Deterministic engines execute. Humans govern."*

[![Backend](https://img.shields.io/badge/API-FastAPI-009688?style=flat-square)](backend/app/main.py)
[![Compute](https://img.shields.io/badge/Compute-DuckDB%20%7C%20PyArrow-FFF000?style=flat-square&logoColor=black)](backend/app/services/harts_lakehouse.py)
[![Storage](https://img.shields.io/badge/Storage-Apache%20Parquet%20(Bronze%2FSilver%2FGold)-50ABF1?style=flat-square)](backend/app/services/harts_lakehouse.py)
[![Frontend](https://img.shields.io/badge/UI-React%2018%20%7C%20TypeScript-3178C6?style=flat-square)](frontend/)
[![Verification](https://img.shields.io/badge/Tests-11%2F11%20Backend%20%7C%200%20TS%20Errors-16A34A?style=flat-square)](#8-verification--reproducibility)

</div>

---

## Abstract

**Harts Dataset** is an open-source, multi-tenant, local-first data engineering platform designed around a strict separation of concerns between **probabilistic AI reasoning**, **deterministic data execution**, and **immutable human governance**.

Conventional data tooling either forces engineers to stitch together disconnected scripts or exposes databases to unvalidated LLM-generated SQL/Python. Harts introduces a unified control plane where advisory agents inspect profiling metadata and business contracts, propose risk-classified execution plans, obtain cryptographically bound human approvals for high-impact operations, and delegate execution strictly to deterministic engines operating on open columnar standards (Apache Arrow & Parquet + DuckDB).

---

## Table of Contents

1. [Design Thesis & Core Invariants](#1-design-thesis--core-invariants)
2. [System Guarantees & Explicit Non-Goals](#2-system-guarantees--explicit-non-goals)
3. [Architecture](#3-architecture)
4. [Core Subsystems](#4-core-subsystems)
5. [Quick Start & Reproducible Setup](#5-quick-start--reproducible-setup)
6. [Workspaces & API Surface](#6-workspaces--api-surface)
7. [Deterministic Showcase Fixture](#7-deterministic-showcase-fixture)
8. [Verification & Reproducibility](#8-verification--reproducibility)
9. [Capability Readiness Matrix](#9-capability-readiness-matrix)
10. [Security Model & Trust Boundaries](#10-security-model--trust-boundaries)
11. [Repository Layout & Technical Docs](#11-repository-layout--technical-docs)

---

## 1. Design Thesis & Core Invariants

1. **Deterministic Execution Over Agent Improvisation.** No LLM directly mutates tables, drops rows, or executes arbitrary SQL/Python. Every mutation passes through typed, deterministic Python/DuckDB services.
2. **Proportional Change Processing.** Incremental change manifests use canonical serialization and SHA-256 content fingerprints to isolate inserts, updates, deletes, and schema drift instead of treating every run as an opaque full refresh.
3. **Business Semantics ≠ Statistical Outliers.** Isolation Forest anomalies and revenue drops trigger analyst review and quarantine queues; only versioned **Business Data Contracts** classify records as business-invalid.
4. **Immutable, Version-Bound Approvals.** Every approval request binds to a SHA-256 `plan_hash` over `{organization_id, dataset_id, dataset_version_id, contract_version, plan}`. Any mutation to the underlying dataset or contract invalidates the approval (`invalidated_stale`) and blocks execution.
5. **Tenant Isolation at Every Boundary.** Every ORM query, Lakehouse namespace (`backend/lakehouse/{org_id}/...`), staging batch, approval, and DAG execution enforces `organization_id` derived strictly from the authenticated JWT context.

---

## 2. System Guarantees & Explicit Non-Goals

| Property | Status | Exact Semantics |
| --- | --- | --- |
| Canonical Row Identity & Diff | **Guaranteed** | Deterministic SHA-256 hash after null, whitespace, and numeric (`100.0 == 100`) normalization |
| DAG Acyclicity & Recovery | **Guaranteed** | Kahn's topological sort rejects cycles; per-node checkpoints enable resume after failure |
| Non-Destructive Security Scan | **Guaranteed** | Flagged/anomalous rows are quarantined (`HartsQuarantineRecord` / `HartsRejectedRecord`), never silently deleted |
| Read-Only Warehouse Queries | **Guaranteed** | DuckDB SQL workspace rejects DDL/DML keywords (`DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`, `COPY`, `ATTACH`, etc.) |
| Multi-Writer ACID on Plain Parquet | **Explicitly NOT Claimed** | Plain Parquet commits record `acid_guarantees: false` (`temp_swap_atomic_rename` + SHA-256 commit ledger only). Full ACID requires Delta Lake or Apache Iceberg. |
| "ELT Funnel" Native Integration | **Explicitly NOT Claimed** | No verified open-source Python package or repository named *ELT Funnel* exists; exposed solely as `ELTFunnelAdapterPlaceholder` (`interface_only`). |

---

## 3. Architecture

### 3.1 Layered Control & Compute Plane

```text
+-------------------------------------------------------------------------+
|  A. PRESENTATION LAYER   React 18 · TypeScript · Vite · Recharts        |
|     Overview · Control Plane · Sources · Explorer/EDA · Quality/PII     |
|     Workbench · Lakehouse/DuckDB SQL · Catalog/Lineage · 21-Agent UI    |
+-------------------------------------------------------------------------+
                                   │  REST / JSON  (/api/v1/harts/*)
+-------------------------------------------------------------------------+
|  B. CONTROL PLANE        FastAPI · JWT Auth · Org RBAC · Tenant Scoping |
|     backend/app/api/harts.py  +  backend/app/api/harts_platform.py      |
+-------------------------------------------------------------------------+
                                   │
+-------------------------------------------------------------------------+
|  C. INTELLIGENCE, GOVERNANCE & EXECUTION                                |
|     Change Intelligence · Business Contracts · AI Governance            |
|     DAG Execution Engine · Transaction / Merge / Rejection Engine       |
+-------------------------------------------------------------------------+
                                   │  Explicit Adapter Interfaces
+-------------------------------------------------------------------------+
|  D. COMPUTE & STORAGE    Local-First, Open Standards                    |
|     Active:   DuckDB · PyArrow · Bronze / Silver / Gold Parquet         |
|     Optional: PostgreSQL+PostGIS · Redis · RabbitMQ · Celery · MLflow   |
|     Adapters: Apache Spark · Delta Lake · Apache Iceberg · Polars       |
+-------------------------------------------------------------------------+
```

### 3.2 Governed Data Lifecycle

```mermaid
flowchart LR
    A["Ingest (CSV/XLSX/JSON/Parquet/SQL)"] --> B["Bronze Snapshot (SHA-256)"]
    B --> C["Profile + 8-Dim Quality + PII"]
    C --> D["Change Manifest (I/U/D + Drift)"]
    D --> E["Contract Validation & Staging"]
    E --> F["Quarantine (Rejected Records)"]
    E --> G{"Risk Level"}
    G -->|"LOW / MEDIUM"| H["Atomic Merge -> Silver/Gold"]
    G -->|"HIGH"| I["Plan-Bound Human Approval"]
    I -->|"Verified plan_hash"| H
    H --> J["Commit Ledger + DuckDB Warehouse"]
```

---

## 4. Core Subsystems

| Subsystem | Module | Key Engineering Mechanisms |
| --- | --- | --- |
| **Change Intelligence** | [`harts_change_intelligence.py`](backend/app/services/harts_change_intelligence.py) | Canonical JSON serialization, SHA-256 fingerprints, insert/update/delete/duplicate detection, schema drift (`added`, `removed`, `type_changes`), watermark tracking |
| **Business Data Contracts** | [`harts_contracts.py`](backend/app/services/harts_contracts.py) | Versioned rules: `required`, `unique`, `allowed_values`, `numeric_range`, `cross_column_gte`, `variation_threshold` (emits review warnings without dropping rows) |
| **Transaction & Merge** | [`harts_transaction.py`](backend/app/services/harts_transaction.py) | Idempotent staging batches, full-provenance `HartsRejectedRecord`, temp-file atomic swap merge, `HartsExecutionCommit` ledger, compensating rollback |
| **DAG Execution Engine** | [`harts_execution.py`](backend/app/services/harts_execution.py) | Kahn topological sort, cycle rejection, dependency failure propagation, idempotency keys, bounded exponential-backoff retries, per-node checkpoints, cancel/resume |
| **AI Governance** | [`harts_ai_governance.py`](backend/app/services/harts_ai_governance.py) | Grounded advisory recommendations, `LOW` / `MEDIUM` / `HIGH` risk classifier, immutable SHA-256 `plan_hash`, automatic stale-approval invalidation |
| **Lakehouse & Warehouse** | [`harts_lakehouse.py`](backend/app/services/harts_lakehouse.py) | Medallion Parquet layers, raw preservation, EDA statistics, 8-dimension quality scoring, `IsolationForest` + rule-based security scan, PII regex/heuristic masking, joins, Star Schema DDL, read-only DuckDB SQL, CSV/XLSX/JSON/Parquet export |
| **21-Agent Orchestrator** | [`harts_agents.py`](backend/app/services/harts_agents.py) | Structured task contracts across 21 specialized agents (`discovery` through `warehouse` + `ai_governance`, `finops`, `recovery`, `mlops`) with approval gating |
| **Adapter Layer** | [`harts_adapters.py`](backend/app/services/harts_adapters.py) | `ELTEngineAdapter` protocol, `HartsLocalELTEngine` (active), live-probed `GET /runtime/capabilities` covering compute, storage, broker, MLOps, and Ollama |

---

## 5. Quick Start & Reproducible Setup

### 5.1 One-Command Local Startup (Windows, Zero Docker)

```powershell
.\scripts\start-local.bat
# Stop:
.\scripts\stop-local.bat
```

### 5.2 Isolated Python Virtual Environment (`.venv`)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r backend\requirements.txt

# Optional ecosystem adapters (compute, ACID formats, workers, MLOps)
python -m pip install polars pyspark deltalake pyiceberg celery kombu mlflow

# Apply migrations and launch API
python -m alembic -c backend\alembic.ini upgrade head
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Launch the frontend in a second terminal:

```powershell
npm --prefix frontend run dev
```

### 5.3 Docker Compose (Core + Optional Profiles)

```powershell
# Core: PostgreSQL + PostGIS, Redis, Backend, Frontend
docker compose -f deployment/docker-compose.local.yml up --build

# Core + optional RabbitMQ (workers) and MLflow (mlops)
docker compose -f deployment/docker-compose.local.yml --profile workers --profile mlops up --build
```

Copy [`deployment/.env.example`](deployment/.env.example) to `.env` before modifying secrets or connection strings. Full hardware baselines and troubleshooting are documented in [`docs/LOCAL_SETUP.md`](docs/LOCAL_SETUP.md).

### 5.4 Endpoints Once Running

| Service | URL |
| --- | --- |
| Web Application | `http://localhost:5173` |
| Harts Control Plane | `http://localhost:5173/app/harts/platform` |
| Harts Lakehouse Overview | `http://localhost:5173/app/harts/overview` |
| OpenAPI / Swagger Specification | `http://127.0.0.1:8000/docs` |
| Live Runtime Capability Probe | `http://127.0.0.1:8000/api/v1/harts/runtime/capabilities` |

### 5.5 Frontend Deployment (Vercel)

[`frontend/vercel.json`](frontend/vercel.json) configures Vite SPA routing. Import this repository into Vercel with **Root Directory** = `frontend` and set `VITE_API_BASE_URL` to your reachable FastAPI endpoint. Local DuckDB/Parquet workloads execute exclusively on your local/self-hosted runtime.

---

## 6. Workspaces & API Surface

### Frontend Workspaces (all include the `+` Quick-Add modal for files, folders & DBs)

| Route | Function |
| --- | --- |
| `/app/harts/overview` | Medallion layer distribution, monitoring alerts, FinOps storage/compute estimates |
| `/app/harts/platform` | Change Intelligence, Business Contracts, Staging/Merge/Rejects, AI & Approval Center, DAG Monitor, Runtime Capabilities |
| `/app/harts/sources` | File/folder ingestion, encrypted DB/API connectors, table discovery |
| `/app/harts/explorer` | Row preview, EDA statistical summary, Recharts histograms, CSV/XLSX/JSON/Parquet export |
| `/app/harts/quality-security` | 8-dimension quality scoring, `IsolationForest` quarantine queue, PII detection & masking |
| `/app/harts/workbench` | Before/after data cleaning, multi-dataset joins, executable Medallion DAG pipelines |
| `/app/harts/lakehouse` | Bronze/Silver/Gold version snapshots, rollback, Star Schema publishing, DuckDB SQL console |
| `/app/harts/governance` | Data catalog, lineage graph, lifecycle governance policies |
| `/app/harts/ai-workspace` | 21-agent orchestrator with execution plan, approval gate, and governance audit |

### REST API Summary (Prefix: `/api/v1/harts`)

| Domain | Endpoints |
| --- | --- |
| **Runtime & Overview** | `GET /overview`, `GET /runtime/capabilities`, `GET /connectors` |
| **Sources & Ingestion** | `GET/POST /sources`, `POST /sources/{id}/test`, `POST /sources/{id}/ingest`, `POST /datasets/upload` |
| **Lakehouse & Warehouse** | `GET /datasets`, `GET /datasets/{id}/preview`, `GET /datasets/{id}/export`, `POST /datasets/{id}/rollback`, `GET /warehouse/tables`, `POST /warehouse/publish`, `POST /warehouse/query` |
| **Quality, Security & PII** | `POST /datasets/{id}/profile`, `POST /datasets/{id}/quality`, `POST /datasets/{id}/security-scan`, `POST /datasets/{id}/privacy-scan`, `POST /quarantine/{id}/resolve` |
| **Change Intel & Contracts** | `GET/POST /change-manifests`, `GET/POST /contracts` |
| **Transactions & Rejects** | `GET/POST /staging/batches`, `POST /staging/batches/{id}/merge`, `GET /commits`, `POST /commits/{id}/rollback`, `GET /rejected-records`, `POST /rejected-records/{id}/resolve` |
| **DAG Execution** | `POST /dags/execute`, `GET /dags/runs`, `POST /dags/runs/{id}/cancel` |
| **AI & Approvals** | `GET /datasets/{id}/recommendations`, `GET/POST /approvals`, `POST /approvals/{id}/decide`, `POST /approvals/{id}/execute` |
| **21-Agent Orchestrator** | `GET /agents/catalog`, `POST /orchestrate`, `GET /orchestrate/runs`, `POST /orchestrate/runs/{id}/approve` |

---

## 7. Deterministic Showcase Fixture

Generate a seeded multi-table e-commerce dataset locally (excluded from Git via `.gitignore`):

```powershell
python scripts/generate_amazon_demo_dataset.py
```

| Artifact (`demo_data/amazon_showcase/`) | Dimensions | Injected Scenarios |
| --- | --- | --- |
| `orders_v1_bronze.csv` | 2,500 × 17 | Duplicates (40), nulls (60), whitespace/casing drift (80), negative revenue (15), invalid `GHOST_STATUS` (10), zero qty (8), `$22k–$68k` spikes (15), PII email/phone |
| `orders_v2_incremental.csv` | 2,500 × 18 | `+70` inserts, `~50` status updates, `-30` deletes, unchanged baseline, added `fulfillment_center` column (schema drift) |
| `customers.csv` | 600 × 6 | Dimension table joinable on `customer_id` |
| `products_catalog.csv` | 120 × 7 | Dimension table joinable on `sku` |
| `amazon_orders_contract.json` & `DEMO_SCRIPT.md` | — | Pre-built business contract and 3-minute walkthrough with DuckDB SQL queries |

---

## 8. Verification & Reproducibility

```powershell
# Backend API, Lakehouse, Platform Engines & Tenant Isolation
python -m unittest discover -s backend/app/tests -v

# Frontend static type check & production bundle
.\frontend\node_modules\.bin\tsc -p frontend/tsconfig.json --noEmit
npm --prefix frontend run build
```

Latest verified outputs:
- `backend/app/tests`: **11 / 11 passed** (`test_harts_dataset.py`, `test_harts_platform.py`, `test_saas_backend.py`)
- `tsc --noEmit` & `vite build`: **0 errors** (`2072` modules transformed)

---

## 9. Capability Readiness Matrix

| Capability | Classification | Notes |
| --- | --- | --- |
| Change Intelligence Engine | **IMPLEMENTED & TESTED** | Canonical SHA-256 fingerprints, I/U/D, duplicates, schema drift, watermarks |
| Business Data Contract Engine | **IMPLEMENTED & TESTED** | Versioned rules + variation threshold warnings |
| Transaction, Merge & Rejection Engine | **IMPLEMENTED & TESTED** | Staging, provenance, rollback; plain Parquet reports `acid_guarantees: false` |
| Deterministic DAG Execution Engine | **IMPLEMENTED & TESTED** | Cycle detection, idempotency, retries/backoff, checkpoints, cancel |
| AI Governance & Stale-Approval Guard | **IMPLEMENTED & TESTED** | Risk levels, immutable `plan_hash`, blocks unapproved/stale execution |
| Medallion Parquet & DuckDB Warehouse | **IMPLEMENTED & TESTED** | Active local compute & storage |
| Multi-Tenant RBAC & Isolation | **IMPLEMENTED & TESTED** | Verified across all new and existing routes |
| Frontend Workspaces & Quick-Add | **IMPLEMENTED & TESTED** | Clean TypeScript & Vite build |
| Spark / Delta Lake / Iceberg / Polars | **ADAPTER / OPTIONAL** | Installable in `.venv`; not yet wired to distributed execution jobs |
| Celery / RabbitMQ / MLflow | **ADAPTER / COMPOSE** | Defined via Compose profiles (`--profile workers --profile mlops`) |
| ELT Funnel | **INTERFACE ONLY** | No verified open-source package found; `HartsLocalELTEngine` active |
| Ollama Local AI | **OPTIONAL** | Transparent deterministic advisory fallback when offline |
| Vercel Deployment | **CONFIG READY** | `frontend/vercel.json` present; manual Vercel import required |

---

## 10. Security Model & Trust Boundaries

- **Credential Protection:** Source credentials are encrypted at rest with HMAC-authenticated encryption and stripped from all API responses.
- **SQL Containment:** Warehouse queries are restricted to read-only `SELECT` / `WITH` / `DESCRIBE` / `SHOW` statements inside an ephemeral DuckDB connection scoped solely to the caller's published tenant tables.
- **Human-in-the-Loop Governance:** Destructive or high-risk actions require explicit approval bound to an immutable `plan_hash` and current `dataset_version_id`.
- **Repository Hygiene:** `.env`, local databases, `demo_data/`, and `backend/lakehouse/` are excluded via `.gitignore`.

---

## 11. Repository Layout & Technical Docs

```text
backend/
  alembic/versions/          # Incremental schema migrations (head: 3bc650f86e26)
  app/api/                   # harts.py & harts_platform.py (/api/v1/harts/*)
  app/models/                # harts_entities.py (22 Harts ORM tables)
  app/services/              # 8 modular deterministic engines & adapters
  app/tests/                 # Integration & tenant-isolation test suites
frontend/
  src/components/harts/      # Reusable + Quick-Add modal (files, folders, DBs)
  src/pages/harts/           # 9 connected workspace views
  vercel.json                # SPA rewrite configuration for Vercel
deployment/                  # docker-compose.local.yml & .env.example
scripts/                     # start-local / stop-local & demo dataset generator
docs/architecture/           # CURRENT_STATE, TARGET_ARCHITECTURE, IMPLEMENTATION_PLAN, DECISIONS
docs/LOCAL_SETUP.md          # Local-first setup & resource baseline guide
```
