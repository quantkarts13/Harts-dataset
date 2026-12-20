# Harts Dataset — MVP Implementation Plan

## Priority Vertical Slice (Executing Now)

1. **Phase A — Discovery & Docs** *(Done)*
   - Repository, dependency, migration, API, and ELT Funnel compatibility audit.
   - `CURRENT_STATE.md`, `TARGET_ARCHITECTURE.md`, `IMPLEMENTATION_PLAN.md`, `DECISIONS.md`.

2. **Phase B — ORM Extensions & Alembic Migration**
   - Extend `backend/app/models/harts_entities.py` non-destructively with:
     - `HartsDataContract` (versioned business rules + revenue/metric variation thresholds)
     - `HartsChangeManifest` (canonical fingerprints, I/U/D counts, schema drift, watermarks)
     - `HartsStagingBatch` (staging validation, merge status, commit metadata, rollback target)
     - `HartsRejectedRecord` (full provenance for every quarantined/rejected row)
     - `HartsDagExecution` (versioned DAG runs, task states, idempotency key, checkpoints, retries)
     - `HartsApprovalRequest` (risk class, immutable plan hash, dataset version hash, expiry/invalidation)
     - `HartsExecutionCommit` (commit audit record with checksum, ACID capability flag, rollback info)
   - Generate and apply Alembic migration cleanly on top of `daddfefdef06`.

3. **Phase C — Core Deterministic Engines & Adapters**
   - `backend/app/services/harts_adapters.py`: `ELTEngineAdapter`, `HartsLocalELTEngine`, `ComputeAdapter` (DuckDB/PyArrow active; Spark contract), `StorageAdapter` (Parquet active; Delta/Iceberg contract), `MLOpsAdapter` (MLflow contract), `AIProviderAdapter` (Ollama + deterministic fallback).
   - `backend/app/services/harts_change_intelligence.py`: canonical JSON serialization, SHA-256 record fingerprints, null/type normalization, insert/update/delete diff, schema-change detection, watermark tracking, incremental manifest builder.
   - `backend/app/services/harts_contracts.py`: business rule validator (required, unique, allowed values, numeric range, cross-column, variation threshold).
   - `backend/app/services/harts_transaction.py`: stage -> contract validate -> reject/quarantine -> merge -> commit -> rollback/recover.
   - `backend/app/services/harts_execution.py`: DAG cycle validation, topological sort, task execution with idempotency keys, retry with exponential backoff, checkpoints, cancellation, resume.
   - `backend/app/services/harts_ai_governance.py`: advisory transformation recommender, risk classifier (`LOW`/`MEDIUM`/`HIGH`), immutable plan hash binding, stale-approval invalidation.

4. **Phase D — API Integration**
   - Companion router `backend/app/api/harts_platform.py` mounted at `/api/v1/harts` in `backend/app/main.py` (preserving every existing endpoint in `harts.py`).

5. **Phase E — Frontend Integration**
   - Extend `frontend/src/services/saasApi.ts` with typed `hartsPlatformApi`.
   - Add cohesive workspace page `frontend/src/pages/harts/HartsPlatformPage.tsx` (Change Intelligence, Business Data Contracts, Staging/Merge & Rejected Records, AI Recommendations & Approval Center, DAG Execution Monitor, Runtime & Adapter Status) wired into `App.tsx` and `SaaSLayout.tsx`.

6. **Phase F — Local Runtime & Vercel Deployment Configs**
   - `deployment/docker-compose.local.yml`, `deployment/.env.example`
   - `scripts/start-local.bat`, `scripts/start-local.sh`, `scripts/stop-local.bat`, `scripts/stop-local.sh`
   - `frontend/vercel.json`, `docs/LOCAL_SETUP.md`

7. **Phase G — Deterministic Testing & Honest Final Report**
   - Add `backend/app/tests/test_harts_platform.py` covering Change Intelligence, DAG Execution, Transaction/Merge/Quarantine, Business Contracts, AI Governance/Stale Approvals, Adapters, and Multi-Tenancy.
   - Run all backend tests, competition tests, TypeScript check, and Vite build.
