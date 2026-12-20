# Architecture Decision Records (ADRs)

## ADR-001: Preserve Existing Codebase & Add Companion Router
- **Decision:** Keep `code/`, `backend/app/api/harts.py`, and existing 15 Harts ORM tables untouched. Add new engines as dedicated service modules and expose new endpoints via `backend/app/api/harts_platform.py` mounted under `/api/v1/harts`.
- **Trade-off:** Slightly more files, zero regression risk to existing 27 competition tests and 7 SaaS/Harts API tests.

## ADR-002: ELT Funnel Adapter Without Fabricated API
- **Decision:** Public search found no verified open-source Python package or GitHub repository named "ELT Funnel" (results pointed to generic ELT tools, funnel analytics scripts, or commercial Funnel.io). We define a strict `ELTEngineAdapter` protocol with capability discovery, validation, submission, status, cancel, error normalization, and retry metadata, implemented by `HartsLocalELTEngine` using DuckDB + PyArrow.
- **Trade-off:** Keeps the architecture pluggable for any future verified ELT engine without pretending an unverified dependency exists.

## ADR-003: Honest Local-First Compute & Storage Guarantees
- **Decision:** Active local execution uses DuckDB, PyArrow, and versioned Parquet files. Spark, Delta Lake, Apache Iceberg, Celery, RabbitMQ, and MLflow are exposed as explicit runtime-probed adapters (plus Docker Compose profiles in `docker-compose.local.yml`), never claimed as active when not installed/connected.
- **Plain Parquet Honesty:** Commits on plain Parquet explicitly record `acid_guarantees: false` and `isolation: temp_swap_atomic_rename`. True multi-writer ACID requires enabling the Delta Lake or Iceberg adapter.

## ADR-004: Immutable Plan-Bound Approvals
- **Decision:** Every `HartsApprovalRequest` stores a deterministic SHA-256 `plan_hash` over `{plan, dataset_id, dataset_version_id, organization_id, contract_version}`. Before execution, the backend recomputes the hash; any change to the dataset version, contract, or plan marks the approval `invalidated_stale` and blocks execution.
- **Trade-off:** Slightly stricter workflow, eliminates TOCTOU (time-of-check to time-of-use) governance bypasses.

## ADR-005: Separate Business Contracts from Statistical Anomalies
- **Decision:** `IsolationForest` findings stay advisory/quarantinable statistical anomalies, while `HartsDataContract` rules explicitly govern business validity (required fields, ranges, allowed values, unique keys, cross-column rules, and variation thresholds such as a 15% revenue drop warning requiring finance review).

## ADR-006: Zero-Cost Credential & Local Path Safety
- **Decision:** Local connectors validate paths against traversal and never expose raw credentials or arbitrary filesystem reads to unauthenticated or cross-tenant callers. All worker/engine calls carry explicit `organization_id` and re-verify ownership against DB rows.
