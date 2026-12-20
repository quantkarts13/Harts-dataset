# Harts Dataset — Target Architecture

Core principle: **"AI recommends. Deterministic engines execute. Humans govern."**

## Layered Architecture

```text
+-------------------------------------------------------------------+
| A. PRESENTATION LAYER (React 18 + TypeScript + Vite + Vercel)     |
|    Existing B2B SaaS + Harts Dataset Workspaces                   |
|    Change Intelligence | Business Contracts | Staging & Merge     |
|    Approval Center | DAG Monitor | Runtime & Adapters             |
+-------------------------------------------------------------------+
                              | REST (/api/v1/harts/*)
+-------------------------------------------------------------------+
| B. CONTROL PLANE (FastAPI + Auth + RBAC + Tenant Isolation)       |
|    harts.py (existing) + harts_platform.py (new vertical slice)   |
+-------------------------------------------------------------------+
                              |
+-------------------------------------------------------------------+
| C. HARTS INTELLIGENCE LAYER                                       |
|    harts_contracts.py          Business Data Contract Engine      |
|    harts_change_intelligence.py Change Manifests & Fingerprinting |
|    harts_ai_governance.py      Risk Classification & Approvals    |
|    harts_agents.py             21-Agent Advisory Orchestrator     |
+-------------------------------------------------------------------+
                              |
+-------------------------------------------------------------------+
| D. WORKFLOW & EXECUTION LAYER                                     |
|    harts_execution.py   DAG validation, retries, checkpoints,     |
|                         idempotency, cancel/resume                |
|    harts_adapters.py    ELT Engine (ELT Funnel contract + local), |
|                         Compute, Storage, AI, MLOps adapters      |
+-------------------------------------------------------------------+
                              |
+-------------------------------------------------------------------+
| E. TRANSACTION, MERGE & QUARANTINE ENGINE                         |
|    harts_transaction.py Staging -> Validate -> Merge -> Commit    |
|                         Row-level Rejected Records & Recovery     |
+-------------------------------------------------------------------+
                              |
+-------------------------------------------------------------------+
| F. COMPUTE & STORAGE (Open Standards, Local-First)                |
|    DuckDB / PyArrow (active) | Spark (adapter)                    |
|    Bronze / Silver / Gold Parquet (active) | Delta/Iceberg (adpt) |
+-------------------------------------------------------------------+
```

## Non-Negotiable Boundaries

1. **Tenant Scoping:** Every ORM query, file path, cache key, task payload, and approval check enforces `organization_id` from the authenticated `AuthContext`.
2. **No Silent Destructive Actions:** High-risk actions (`delete`, `pii_change`, `schema_migration`, `financial_modification`, `large_scale_update`, `production_change`) always require an immutable-hash-bound `HartsApprovalRequest`.
3. **No Fabricated Guarantees:** Plain Parquet storage explicitly reports `acid_guarantees: false` (atomic temp-file swap + SHA-256 commit metadata only; full ACID requires Delta Lake or Apache Iceberg).
4. **Local-First Control/Compute Split:** Frontend (local or Vercel) communicates via configurable API base URL with the local or hosted FastAPI runtime; browser code never touches the filesystem directly.
