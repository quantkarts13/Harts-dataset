"""SQLAlchemy ORM entities for Harts Dataset: Data Engineering, Lakehouse & Warehouse."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..db.session import Base


def _uuid() -> str:
    return uuid.uuid4().hex


def _now() -> datetime:
    return datetime.now(timezone.utc)


class HartsDataSource(Base):
    __tablename__ = "harts_data_sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    connector_type: Mapped[str] = mapped_column(String(64), nullable=False)
    config_json: Mapped[dict] = mapped_column(JSON, default=dict)
    encrypted_credentials: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="configured", nullable=False)
    sync_frequency: Mapped[str] = mapped_column(String(32), default="manual", nullable=False)
    schema_metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class HartsDataset(Base):
    __tablename__ = "harts_datasets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("harts_data_sources.id", ondelete="SET NULL"), nullable=True)
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    current_layer: Mapped[str] = mapped_column(String(24), default="bronze", nullable=False, index=True)
    current_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    row_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    column_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    schema_json: Mapped[dict] = mapped_column(JSON, default=dict)
    classification: Mapped[str] = mapped_column(String(32), default="internal", nullable=False)
    pii_detected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    quality_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    retention_days: Mapped[int] = mapped_column(Integer, default=365, nullable=False)
    legal_hold: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class HartsDatasetVersion(Base):
    __tablename__ = "harts_dataset_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("harts_datasets.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    layer: Mapped[str] = mapped_column(String(24), nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    raw_file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    checksum_sha256: Mapped[str] = mapped_column(String(128), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    schema_json: Mapped[dict] = mapped_column(JSON, default=dict)
    parent_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    operation_summary: Mapped[str] = mapped_column(String(255), default="initial_ingest", nullable=False)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class HartsIngestionJob(Base):
    __tablename__ = "harts_ingestion_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("harts_data_sources.id", ondelete="SET NULL"), nullable=True)
    dataset_id: Mapped[str | None] = mapped_column(ForeignKey("harts_datasets.id", ondelete="SET NULL"), nullable=True)
    mode: Mapped[str] = mapped_column(String(32), default="file", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="completed", nullable=False)
    records_read: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    records_written: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    checksum_sha256: Mapped[str | None] = mapped_column(String(128), nullable=True)
    checkpoint_json: Mapped[dict] = mapped_column(JSON, default=dict)
    logs_json: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class HartsProfilingReport(Base):
    __tablename__ = "harts_profiling_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("harts_datasets.id", ondelete="CASCADE"), nullable=False, index=True)
    version_id: Mapped[str] = mapped_column(String(36), nullable=False)
    summary_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class HartsQualityAssessment(Base):
    __tablename__ = "harts_quality_assessments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("harts_datasets.id", ondelete="CASCADE"), nullable=False, index=True)
    version_id: Mapped[str] = mapped_column(String(36), nullable=False)
    overall_score: Mapped[float] = mapped_column(Float, nullable=False)
    dimension_scores_json: Mapped[dict] = mapped_column(JSON, default=dict)
    column_scores_json: Mapped[dict] = mapped_column(JSON, default=dict)
    issues_json: Mapped[list] = mapped_column(JSON, default=list)
    methodology_note: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class HartsSecurityFinding(Base):
    __tablename__ = "harts_security_findings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("harts_datasets.id", ondelete="CASCADE"), nullable=False, index=True)
    finding_type: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(24), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.8, nullable=False)
    affected_records_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sample_rows_json: Mapped[list] = mapped_column(JSON, default=list)
    detection_reason: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_json: Mapped[dict] = mapped_column(JSON, default=dict)
    recommended_action: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class HartsQuarantineRecord(Base):
    __tablename__ = "harts_quarantine_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("harts_datasets.id", ondelete="CASCADE"), nullable=False, index=True)
    finding_id: Mapped[str | None] = mapped_column(ForeignKey("harts_security_findings.id", ondelete="SET NULL"), nullable=True)
    row_indices_json: Mapped[list] = mapped_column(JSON, default=list)
    quarantined_data_json: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(32), default="quarantined", nullable=False)
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class HartsPipeline(Base):
    __tablename__ = "harts_pipelines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    pipeline_type: Mapped[str] = mapped_column(String(32), default="medallion", nullable=False)
    dag_steps_json: Mapped[list] = mapped_column(JSON, default=list)
    schedule_cron: Mapped[str | None] = mapped_column(String(64), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class HartsPipelineRun(Base):
    __tablename__ = "harts_pipeline_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    pipeline_id: Mapped[str] = mapped_column(ForeignKey("harts_pipelines.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), default="completed", nullable=False)
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    records_processed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    step_logs_json: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class HartsLineageEdge(Base):
    __tablename__ = "harts_lineage_edges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    source_dataset_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    target_dataset_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    operation: Mapped[str] = mapped_column(String(64), nullable=False)
    details_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class HartsWarehouseTable(Base):
    __tablename__ = "harts_warehouse_tables"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("harts_datasets.id", ondelete="CASCADE"), nullable=False, index=True)
    table_name: Mapped[str] = mapped_column(String(128), nullable=False)
    model_type: Mapped[str] = mapped_column(String(32), default="fact", nullable=False)
    schema_json: Mapped[dict] = mapped_column(JSON, default=dict)
    partition_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    row_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    parquet_path: Mapped[str] = mapped_column(String(500), nullable=False)
    sql_ddl: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class HartsOrchestratorRun(Base):
    __tablename__ = "harts_orchestrator_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    user_instruction: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="completed", nullable=False)
    execution_plan_json: Mapped[list] = mapped_column(JSON, default=list)
    agent_assignments_json: Mapped[list] = mapped_column(JSON, default=list)
    agent_logs_json: Mapped[list] = mapped_column(JSON, default=list)
    final_report_json: Mapped[dict] = mapped_column(JSON, default=dict)
    governance_eval_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class HartsGovernancePolicy(Base):
    __tablename__ = "harts_governance_policies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    policy_type: Mapped[str] = mapped_column(String(64), nullable=False)
    rules_json: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class HartsMonitoringAlert(Base):
    __tablename__ = "harts_monitoring_alerts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    dataset_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    alert_type: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(24), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class HartsDataContract(Base):
    """Versioned business data contract governing validity separately from statistical anomalies."""
    __tablename__ = "harts_data_contracts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("harts_datasets.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    primary_key_columns_json: Mapped[list] = mapped_column(JSON, default=list)
    rules_json: Mapped[list] = mapped_column(JSON, default=list)
    thresholds_json: Mapped[dict] = mapped_column(JSON, default=dict)
    freshness_max_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    min_quality_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    approved_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class HartsChangeManifest(Base):
    """Incremental change intelligence manifest with canonical record fingerprints."""
    __tablename__ = "harts_change_manifests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("harts_datasets.id", ondelete="CASCADE"), nullable=False, index=True)
    base_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    target_version_id: Mapped[str] = mapped_column(String(36), nullable=False)
    primary_key_columns_json: Mapped[list] = mapped_column(JSON, default=list)
    source_capability: Mapped[str] = mapped_column(String(48), default="snapshot_diff", nullable=False)
    watermark_column: Mapped[str | None] = mapped_column(String(128), nullable=True)
    watermark_value: Mapped[str | None] = mapped_column(String(255), nullable=True)
    inserted_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    deleted_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unchanged_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duplicate_key_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    schema_changes_json: Mapped[dict] = mapped_column(JSON, default=dict)
    fingerprints_json: Mapped[dict] = mapped_column(JSON, default=dict)
    changed_keys_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class HartsStagingBatch(Base):
    """Transaction staging batch prior to atomic stage-to-target merge."""
    __tablename__ = "harts_staging_batches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("harts_datasets.id", ondelete="CASCADE"), nullable=False, index=True)
    contract_id: Mapped[str | None] = mapped_column(ForeignKey("harts_data_contracts.id", ondelete="SET NULL"), nullable=True)
    source_version_id: Mapped[str] = mapped_column(String(36), nullable=False)
    target_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    staging_parquet_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="staged", nullable=False)
    valid_row_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rejected_row_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    conflict_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    warnings_json: Mapped[list] = mapped_column(JSON, default=list)
    validation_summary_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class HartsRejectedRecord(Base):
    """Row-level rejection and quarantine provenance record."""
    __tablename__ = "harts_rejected_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("harts_datasets.id", ondelete="CASCADE"), nullable=False, index=True)
    batch_id: Mapped[str | None] = mapped_column(ForeignKey("harts_staging_batches.id", ondelete="SET NULL"), nullable=True, index=True)
    record_identifier: Mapped[str] = mapped_column(String(255), nullable=False)
    source_identifier: Mapped[str] = mapped_column(String(255), nullable=False)
    pipeline_identifier: Mapped[str] = mapped_column(String(255), default="manual_merge", nullable=False)
    failed_rule: Mapped[str] = mapped_column(String(255), nullable=False)
    rejection_reason: Mapped[str] = mapped_column(Text, nullable=False)
    processing_attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    recoverability_status: Mapped[str] = mapped_column(String(32), default="correctable", nullable=False)
    payload_json: Mapped[dict] = mapped_column(JSON, default=dict)
    resolution_status: Mapped[str] = mapped_column(String(32), default="quarantined", nullable=False)
    resolved_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class HartsExecutionCommit(Base):
    """Immutable commit ledger for published target dataset versions."""
    __tablename__ = "harts_execution_commits"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("harts_datasets.id", ondelete="CASCADE"), nullable=False, index=True)
    batch_id: Mapped[str | None] = mapped_column(ForeignKey("harts_staging_batches.id", ondelete="SET NULL"), nullable=True)
    previous_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    committed_version_id: Mapped[str] = mapped_column(String(36), nullable=False)
    storage_format: Mapped[str] = mapped_column(String(32), default="parquet", nullable=False)
    acid_guarantees: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    isolation_note: Mapped[str] = mapped_column(String(255), default="temp_swap_atomic_rename", nullable=False)
    checksum_sha256: Mapped[str] = mapped_column(String(128), nullable=False)
    rows_merged: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rows_rejected: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="committed", nullable=False)
    committed_by: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class HartsDagExecution(Base):
    """Versioned DAG execution with checkpoints, retries, idempotency, and cancellation."""
    __tablename__ = "harts_dag_executions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    dataset_id: Mapped[str | None] = mapped_column(ForeignKey("harts_datasets.id", ondelete="SET NULL"), nullable=True, index=True)
    pipeline_name: Mapped[str] = mapped_column(String(255), nullable=False)
    dag_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    engine_name: Mapped[str] = mapped_column(String(64), default="harts_local_elt", nullable=False)
    dag_definition_json: Mapped[list] = mapped_column(JSON, default=list)
    execution_order_json: Mapped[list] = mapped_column(JSON, default=list)
    task_states_json: Mapped[dict] = mapped_column(JSON, default=dict)
    checkpoint_json: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    cancelled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class HartsApprovalRequest(Base):
    """Immutable plan- and dataset-version-bound human governance approval."""
    __tablename__ = "harts_approval_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("harts_datasets.id", ondelete="CASCADE"), nullable=False, index=True)
    dataset_version_id: Mapped[str] = mapped_column(String(36), nullable=False)
    contract_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    contract_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False)  # LOW, MEDIUM, HIGH
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    plan_json: Mapped[dict] = mapped_column(JSON, default=dict)
    plan_hash: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    requested_by: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    decided_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class HartsRelationalProposal(Base):
    """Proposed relational schema (single-table or normalized) derived from flat file data."""
    __tablename__ = "harts_relational_proposals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("harts_datasets.id", ondelete="CASCADE"), nullable=False, index=True)
    dataset_version_id: Mapped[str] = mapped_column(String(36), nullable=False)
    mode: Mapped[str] = mapped_column(String(32), default="single_table", nullable=False)
    proposed_tables_json: Mapped[list] = mapped_column(JSON, default=list)
    relationships_json: Mapped[list] = mapped_column(JSON, default=list)
    candidate_keys_json: Mapped[dict] = mapped_column(JSON, default=dict)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    ddl_sql: Mapped[str] = mapped_column(Text, nullable=False)
    plan_hash: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), default="draft", nullable=False)
    approved_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class HartsDbMaterialization(Base):
    """Audit record for transactional loads into PostgreSQL, SQLite, SQL dump, or MongoDB."""
    __tablename__ = "harts_db_materializations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    proposal_id: Mapped[str] = mapped_column(ForeignKey("harts_relational_proposals.id", ondelete="CASCADE"), nullable=False, index=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("harts_datasets.id", ondelete="CASCADE"), nullable=False, index=True)
    target_type: Mapped[str] = mapped_column(String(32), nullable=False)  # postgresql, sqlite, mongodb, sql_dump
    target_schema: Mapped[str | None] = mapped_column(String(128), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    table_row_counts_json: Mapped[dict] = mapped_column(JSON, default=dict)
    rejected_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="committed", nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    executed_by: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class HartsCopilotPlan(Base):
    """Human-in-the-loop Copilot action plan with immutable hash, diff preview & rollback handle."""
    __tablename__ = "harts_copilot_plans"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), nullable=False, index=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("harts_datasets.id", ondelete="CASCADE"), nullable=False, index=True)
    dataset_version_id: Mapped[str] = mapped_column(String(36), nullable=False)
    contract_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    user_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False)  # LOW, MEDIUM, HIGH
    requires_permission: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    privacy_scope: Mapped[str] = mapped_column(String(32), default="schema_only", nullable=False)
    provider_used: Mapped[str] = mapped_column(String(32), nullable=False)
    model_used: Mapped[str] = mapped_column(String(128), nullable=False)
    fallback_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    diff_preview_json: Mapped[dict] = mapped_column(JSON, default=dict)
    action_payload_json: Mapped[dict] = mapped_column(JSON, default=dict)
    plan_hash: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    approval_request_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    rollback_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    execution_result_json: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(32), default="proposed", nullable=False)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    decided_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

