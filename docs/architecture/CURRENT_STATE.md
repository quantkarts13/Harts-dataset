# Harts Dataset — Current State Audit

_Verified on 2026-12-20 on branch `saas/hr-agent-orchestrator`._

## 1. Repository Layout

| Directory | Purpose | Verified File Count |
| --- | --- | --- |
| `code/` | Preserved competition decision engine, dynamic tool loop, evaluator, ML advisory | 35 Python files |
| `backend/` | Multi-tenant B2B SaaS API (FastAPI + SQLAlchemy + Alembic) & Harts Dataset Lakehouse | 32 Python files |
| `frontend/` | React 18 + TypeScript + Vite + Recharts UI | 48 source files |
| `deployment/` | Dockerfiles, compose files, Nginx, Render config, deployment guide | 7 files |
| `dataset/` | Preserved competition input datasets (read-only) | Intact |

## 2. Installed vs. Missing Runtime Dependencies (Verified)

| Package | Status | Role |
| --- | --- | --- |
| `pyarrow`, `duckdb`, `pandas`, `numpy`, `openpyxl`, `scikit-learn` | Installed | Local compute, Parquet lakehouse, DuckDB SQL, profiling, ML |
| `redis`, `psycopg2` | Installed | Cache / task-state adapter & PostgreSQL driver |
| `polars`, `pyspark`, `deltalake`, `pyiceberg` | Not installed locally | Optional distributed compute / ACID table adapters |
| `celery`, `kombu` | Not installed locally | Optional async worker / RabbitMQ broker integration |
| `mlflow` | Not installed locally | Optional experiment tracking |

## 3. Database & Migrations

Current Alembic head: `daddfefdef06`.

1. `65213dd82c48_initial_multi_tenant_b2b_saas_schema.py` — 18 multi-tenant B2B SaaS ORM tables.
2. `293afdad00cf_add_postgis_geospatial_fields_to_.py` — PostGIS / geospatial campaign scope fields.
3. `daddfefdef06_add_harts_dataset_lakehouse_and_.py` — 15 Harts Dataset ORM tables (`harts_data_sources`, `harts_datasets`, `harts_dataset_versions`, `harts_ingestion_jobs`, `harts_profiling_reports`, `harts_quality_assessments`, `harts_security_findings`, `harts_quarantine_records`, `harts_pipelines`, `harts_pipeline_runs`, `harts_lineage_edges`, `harts_warehouse_tables`, `harts_orchestrator_runs`, `harts_governance_policies`, `harts_monitoring_alerts`).

## 4. Feature-to-Code Mapping (Existing Reusable Modules)

| Capability | Existing Module | Reuse Strategy |
| --- | --- | --- |
| Auth, JWT, RBAC, Tenant Isolation | `backend/app/core/permissions.py`, `backend/app/core/security.py` | Reuse unchanged via `require_permission` |
| Audit Logging | `backend/app/services/audit_service.py` | Reuse `record_audit_log` |
| Cache / Task State | `backend/app/core/cache.py` | Reuse with Redis + in-memory fallback |
| Lakehouse Parquet I/O, Profiling, Quality, Security, Privacy, DuckDB SQL | `backend/app/services/harts_lakehouse.py` | Reuse directly; wrap with adapters |
| 21-Agent Coordinator | `backend/app/services/harts_agents.py` | Extend to emit risk-classified plans & call deterministic engines |
| Existing API Routes | `backend/app/api/harts.py` | Preserve all routes; mount companion `harts_platform.py` under `/api/v1/harts` |
| Frontend API Client & Modal | `frontend/src/services/saasApi.ts`, `frontend/src/components/harts/HartsAddDatasetModal.tsx` | Reuse and extend |

## 5. Identified Gaps Addressed in This Milestone

1. **Change Intelligence:** No canonical record fingerprinting, insert/update/delete diffing, schema drift detection, watermarks, or change manifests.
2. **Business Data Contracts:** No versioned contract rules (required, unique, allowed values, ranges, cross-column, variation thresholds) separated from statistical anomalies.
3. **Transaction, Merge & Rejection Engine:** Cleaning overwrites whole versions without a staging batch, row-level rejection provenance, stage-to-target merge, or atomic commit metadata.
4. **Execution Engine & DAG Validation:** Pipelines executed sequentially with no cycle detection, idempotency keys, retry/backoff, checkpoints, cancellation, or ELT adapter contract.
5. **AI Governance & Approval Binding:** Approvals were boolean run flags rather than immutable plan/dataset-version-bound records with stale-approval invalidation and risk classification.
6. **ELT Funnel Compatibility:** No verified open-source Python package named "ELT Funnel" was found in public registries; requires an adapter contract backed by Harts deterministic local execution.
7. **Local-First Runtime & Vercel Config:** Missing `docker-compose.local.yml`, `scripts/start-local.*`, `scripts/stop-local.*`, `docs/LOCAL_SETUP.md`, and `frontend/vercel.json`.
