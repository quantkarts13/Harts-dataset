"""Transactional Universal File-to-Database Converter & Materializer.

Converts an uploaded flat dataset (CSV, TSV, TXT, Excel, JSON, Parquet) into:
1. PostgreSQL relational tables (via SQLAlchemy URL, parent->child transaction with ROLLBACK)
2. SQLite relational database (.db / .sqlite with PRAGMA foreign_keys = ON, full rollback)
3. Portable SQL dump (.sql containing full DDL + escaped INSERTs in parent->child order)
4. MongoDB document collections (NDJSON/JSON bundle, plus live insert if pymongo & URI provided)

Enforces:
- Immutable plan_hash binding (dataset version + tables + confirmed relationships)
- Only 'user_confirmed' foreign keys are emitted/enforced
- Invalid rows (null PK, duplicate PK, unresolvable FK) are quarantined into HartsRejectedRecord
- Stale approvals invalidated automatically if dataset version changed
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from ..models.harts_entities import (
    HartsDataset,
    HartsDbMaterialization,
    HartsLineageEdge,
    HartsRejectedRecord,
    HartsRelationalProposal,
)
from . import harts_lakehouse as lh
from . import harts_schema_infer as infer


def _proposal_hash(org_id: str, dataset_id: str, version_id: str, tables: list, relationships: list) -> str:
    payload = {
        "organization_id": org_id,
        "dataset_id": dataset_id,
        "dataset_version_id": version_id,
        "tables": tables,
        "relationships": relationships,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def create_relational_proposal(
    db: Session,
    *,
    org_id: str,
    user_id: str,
    dataset_id: str,
    force_single_table: bool = False,
) -> HartsRelationalProposal:
    ds, ver = lh.get_dataset_and_version(db, org_id, dataset_id)
    df = lh.load_version_df(ver)
    res = infer.propose_relational_schema(df, ds.name, force_single_table=force_single_table)
    plan_hash = _proposal_hash(org_id, ds.id, ver.id, res["tables"], res["relationships"])

    prop = HartsRelationalProposal(
        organization_id=org_id,
        dataset_id=ds.id,
        dataset_version_id=ver.id,
        mode=res["mode"],
        proposed_tables_json=res["tables"],
        relationships_json=res["relationships"],
        candidate_keys_json=res["candidate_keys"],
        rationale=res["rationale"],
        ddl_sql=res["ddl_sql"],
        plan_hash=plan_hash,
        status="draft",
        created_by=user_id,
    )
    db.add(prop)
    db.flush()
    return prop


def update_proposal_relationships(
    db: Session,
    *,
    org_id: str,
    proposal_id: str,
    confirmed_relationship_ids: list[str] | None = None,
    rejected_relationship_ids: list[str] | None = None,
) -> HartsRelationalProposal:
    prop = (
        db.query(HartsRelationalProposal)
        .filter(HartsRelationalProposal.id == proposal_id, HartsRelationalProposal.organization_id == org_id)
        .first()
    )
    if not prop:
        raise ValueError("Relational proposal not found for this organization.")

    rels = [dict(r) for r in (prop.relationships_json or [])]
    confirm_set = set(confirmed_relationship_ids or [])
    reject_set = set(rejected_relationship_ids or [])
    for rel in rels:
        if rel["id"] in confirm_set:
            rel["origin"] = "user_confirmed"
        elif rel["id"] in reject_set:
            rel["origin"] = "rejected"

    active_rels = [r for r in rels if r.get("origin") != "rejected"]
    prop.relationships_json = rels
    prop.ddl_sql = infer.generate_sql_ddl(
        prop.proposed_tables_json,
        active_rels,
        dialect="postgresql",
        include_inferred_fks=False,
    )
    prop.plan_hash = _proposal_hash(org_id, prop.dataset_id, prop.dataset_version_id, prop.proposed_tables_json, rels)
    # Any edit requires fresh approval
    if prop.status == "approved":
        prop.status = "draft"
    db.flush()
    return prop


def approve_relational_proposal(
    db: Session,
    *,
    org_id: str,
    user_id: str,
    proposal_id: str,
) -> HartsRelationalProposal:
    prop = (
        db.query(HartsRelationalProposal)
        .filter(HartsRelationalProposal.id == proposal_id, HartsRelationalProposal.organization_id == org_id)
        .first()
    )
    if not prop:
        raise ValueError("Relational proposal not found for this organization.")
    ds = db.query(HartsDataset).filter(HartsDataset.id == prop.dataset_id, HartsDataset.organization_id == org_id).first()
    if not ds or ds.current_version_id != prop.dataset_version_id:
        prop.status = "invalidated_stale"
        db.flush()
        raise ValueError("Dataset version changed since proposal creation; re-analyze schema first.")

    prop.status = "approved"
    prop.approved_by = user_id
    prop.approved_at = datetime.now(timezone.utc)
    db.flush()
    return prop


def _build_normalized_table_frames(
    df: pd.DataFrame,
    tables: list[dict[str, Any]],
    relationships: list[dict[str, Any]],
) -> tuple[dict[str, pd.DataFrame], list[dict[str, Any]]]:
    """Split a flat DataFrame into ordered dimension + fact frames and collect rejected rows."""
    frames: dict[str, pd.DataFrame] = {}
    rejected: list[dict[str, Any]] = []
    fk_maps: dict[str, dict[Any, int]] = {}
    dim_tables = [t for t in tables if t.get("role") == "dimension"]
    fact_tables = [t for t in tables if t.get("role") != "dimension"]

    # 1. Dimension tables first (parent)
    for tbl in dim_tables:
        tname = tbl["table_name"]
        pk_col = tbl["primary_key"][0]
        nk = tbl["natural_key"]
        src_cols = [c for c in tbl["source_columns"] if c in df.columns]
        sub = df[src_cols].copy()

        # Quarantine rows missing natural key
        missing_nk = sub[nk].isna() | (sub[nk].astype(str).str.strip() == "")
        for idx in sub[missing_nk].index:
            rejected.append({
                "record_identifier": f"{tname}:row:{idx}",
                "failed_rule": f"not_null:{nk}",
                "rejection_reason": f"Missing natural key '{nk}' required for dimension table '{tname}'.",
                "payload": {str(k): (None if pd.isna(v) else str(v)) for k, v in df.loc[idx].to_dict().items()},
            })
        sub = sub[~missing_nk].drop_duplicates(subset=[nk], keep="first").reset_index(drop=True)
        sub.insert(0, pk_col, range(1, len(sub) + 1))

        # Rename columns to sql_name
        rename_map = {c["name"]: c["sql_name"] for c in tbl["columns"] if c["name"] in sub.columns}
        sub = sub.rename(columns=rename_map)
        frames[tname] = sub
        fk_maps[tname] = dict(zip(sub[infer._safe_ident(nk)], sub[pk_col]))

    # 2. Fact / Single table (child)
    for tbl in fact_tables:
        tname = tbl["table_name"]
        src_cols = [c for c in tbl["source_columns"] if c in df.columns]
        work = df.copy()
        out = pd.DataFrame(index=work.index)

        pk_col = tbl["primary_key"][0]
        has_surrogate = any(c.get("is_surrogate") and c.get("is_pk") for c in tbl["columns"])
        if has_surrogate:
            out[pk_col] = range(1, len(work) + 1)

        # Attach FK surrogate IDs
        for dt in dim_tables:
            fk_col = dt["primary_key"][0]
            nk = dt["natural_key"]
            out[fk_col] = work[nk].map(fk_maps[dt["table_name"]])

        # Attach remaining columns
        for c in src_cols:
            out[infer._safe_ident(c)] = work[c]

        # Validate PK non-null & uniqueness (when natural PK is used)
        bad_indices: set[int] = set()
        if not has_surrogate and pk_col in out.columns:
            null_mask = out[pk_col].isna() | (out[pk_col].astype(str).str.strip() == "")
            for idx in out[null_mask].index:
                bad_indices.add(int(idx))
                rejected.append({
                    "record_identifier": f"{tname}:row:{idx}",
                    "failed_rule": f"primary_key_not_null:{pk_col}",
                    "rejection_reason": f"Primary key '{pk_col}' is null or empty.",
                    "payload": {str(k): (None if pd.isna(v) else str(v)) for k, v in work.loc[idx].to_dict().items()},
                })
            valid_pk = out[~null_mask]
            dup_mask = valid_pk.duplicated(subset=[pk_col], keep="first")
            for idx in valid_pk[dup_mask].index:
                bad_indices.add(int(idx))
                rejected.append({
                    "record_identifier": f"{tname}:{valid_pk.at[idx, pk_col]}",
                    "failed_rule": f"primary_key_unique:{pk_col}",
                    "rejection_reason": f"Duplicate primary key value '{valid_pk.at[idx, pk_col]}'.",
                    "payload": {str(k): (None if pd.isna(v) else str(v)) for k, v in work.loc[idx].to_dict().items()},
                })

        # Validate FK integrity for dimension lookups
        for dt in dim_tables:
            fk_col = dt["primary_key"][0]
            null_fk = out[fk_col].isna()
            for idx in out[null_fk].index:
                if int(idx) not in bad_indices:
                    bad_indices.add(int(idx))
                    rejected.append({
                        "record_identifier": f"{tname}:row:{idx}",
                        "failed_rule": f"foreign_key:{fk_col}",
                        "rejection_reason": f"Unresolved foreign key reference to '{dt['table_name']}.{fk_col}'.",
                        "payload": {str(k): (None if pd.isna(v) else str(v)) for k, v in work.loc[idx].to_dict().items()},
                    })

        if bad_indices:
            out = out.drop(index=sorted(bad_indices)).reset_index(drop=True)
        frames[tname] = out

    return frames, rejected


def _sql_literal(val: Any) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return "NULL"
    try:
        if pd.isna(val):
            return "NULL"
    except Exception:
        pass
    if isinstance(val, bool):
        return "TRUE" if val else "FALSE"
    if isinstance(val, (int, float)):
        return str(val)
    escaped = str(val).replace("'", "''")
    return f"'{escaped}'"


def export_sql_dump(
    db: Session,
    *,
    org_id: str,
    proposal_id: str,
    dialect: str = "postgresql",
    schema_name: str | None = None,
) -> tuple[bytes, str]:
    prop = (
        db.query(HartsRelationalProposal)
        .filter(HartsRelationalProposal.id == proposal_id, HartsRelationalProposal.organization_id == org_id)
        .first()
    )
    if not prop:
        raise ValueError("Relational proposal not found for this organization.")
    ds, ver = lh.get_dataset_and_version(db, org_id, prop.dataset_id, prop.dataset_version_id)
    df = lh.load_version_df(ver)
    active_rels = [r for r in (prop.relationships_json or []) if r.get("origin") != "rejected"]
    ddl = infer.generate_sql_ddl(prop.proposed_tables_json, active_rels, dialect=dialect, schema_name=schema_name, include_inferred_fks=False)
    frames, _ = _build_normalized_table_frames(df, prop.proposed_tables_json, active_rels)

    prefix = f'"{infer._safe_ident(schema_name)}".' if (dialect.lower().startswith("post") and schema_name) else ""
    parts = [f"-- Harts Dataset SQL Export ({dialect})", "-- Generated from immutable version snapshot", ddl, "BEGIN;"]
    for tname, tdf in frames.items():
        cols = [f'"{c}"' for c in tdf.columns]
        col_list = ", ".join(cols)
        for row in tdf.itertuples(index=False, name=None):
            vals = ", ".join(_sql_literal(v) for v in row)
            parts.append(f'INSERT INTO {prefix}"{infer._safe_ident(tname)}" ({col_list}) VALUES ({vals});')
    parts.append("COMMIT;")
    return "\n".join(parts).encode("utf-8"), f"{infer._safe_ident(ds.name)}_{dialect}.sql"


def export_mongodb_bundle(
    db: Session,
    *,
    org_id: str,
    proposal_id: str,
) -> tuple[bytes, str]:
    """Export normalized collections as a MongoDB-ready JSON document bundle."""
    prop = (
        db.query(HartsRelationalProposal)
        .filter(HartsRelationalProposal.id == proposal_id, HartsRelationalProposal.organization_id == org_id)
        .first()
    )
    if not prop:
        raise ValueError("Relational proposal not found for this organization.")
    ds, ver = lh.get_dataset_and_version(db, org_id, prop.dataset_id, prop.dataset_version_id)
    df = lh.load_version_df(ver)
    active_rels = [r for r in (prop.relationships_json or []) if r.get("origin") != "rejected"]
    frames, rejected = _build_normalized_table_frames(df, prop.proposed_tables_json, active_rels)

    collections = {
        tname: json.loads(tdf.to_json(orient="records", date_format="iso"))
        for tname, tdf in frames.items()
    }
    bundle = {
        "format": "mongodb_collection_bundle",
        "dataset": ds.name,
        "proposal_id": prop.id,
        "mode": prop.mode,
        "collections": collections,
        "relationships": active_rels,
        "rejected_count": len(rejected),
        "import_hint": "Use mongoimport --collection <name> --file <collection>.json --jsonArray",
    }
    return json.dumps(bundle, indent=2).encode("utf-8"), f"{infer._safe_ident(ds.name)}_mongodb.json"


def materialize_proposal(
    db: Session,
    *,
    org_id: str,
    user_id: str,
    proposal_id: str,
    target_type: str,
    target_url: str,
    target_schema: str | None = None,
    idempotency_key: str | None = None,
    force_fail_after_first: bool = False,
) -> HartsDbMaterialization:
    """Transactionally load an APPROVED relational proposal into SQLite or PostgreSQL."""
    prop = (
        db.query(HartsRelationalProposal)
        .filter(HartsRelationalProposal.id == proposal_id, HartsRelationalProposal.organization_id == org_id)
        .first()
    )
    if not prop:
        raise ValueError("Relational proposal not found for this organization.")
    idem = idempotency_key or hashlib.sha256(f"{org_id}:{prop.id}:{target_type}:{target_url}:{target_schema or ''}".encode("utf-8")).hexdigest()[:32]
    existing = (
        db.query(HartsDbMaterialization)
        .filter(
            HartsDbMaterialization.organization_id == org_id,
            HartsDbMaterialization.proposal_id == prop.id,
            HartsDbMaterialization.idempotency_key == idem,
            HartsDbMaterialization.status == "committed",
        )
        .first()
    )
    if existing:
        return existing

    if prop.status != "approved":
        raise ValueError(f"Proposal must be 'approved' before materialization (current status: '{prop.status}').")

    ds = db.query(HartsDataset).filter(HartsDataset.id == prop.dataset_id, HartsDataset.organization_id == org_id).first()
    if not ds or ds.current_version_id != prop.dataset_version_id:
        prop.status = "invalidated_stale"
        db.flush()
        raise ValueError("Stale proposal invalidated: dataset version changed after approval.")

    _, ver = lh.get_dataset_and_version(db, org_id, prop.dataset_id, prop.dataset_version_id)
    df = lh.load_version_df(ver)
    active_rels = [r for r in (prop.relationships_json or []) if r.get("origin") != "rejected"]
    frames, rejected = _build_normalized_table_frames(df, prop.proposed_tables_json, active_rels)
    ddl = infer.generate_sql_ddl(prop.proposed_tables_json, active_rels, dialect=target_type, schema_name=target_schema, include_inferred_fks=False)

    # Persist rejected records for governance audit
    for r in rejected:
        db.add(
            HartsRejectedRecord(
                organization_id=org_id,
                dataset_id=ds.id,
                record_identifier=r["record_identifier"],
                source_identifier=f"proposal:{prop.id}",
                pipeline_identifier=f"materialize:{target_type}",
                failed_rule=r["failed_rule"],
                rejection_reason=r["rejection_reason"],
                processing_attempt=1,
                recoverability_status="correctable",
                payload_json=r["payload"],
                resolution_status="quarantined",
            )
        )

    counts: dict[str, int] = {}
    status = "committed"
    err_msg: str | None = None

    if target_type == "sqlite":
        db_path = Path(target_url.replace("sqlite:///", "", 1))
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path))
        try:
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("BEGIN;")
            for stmt in [s.strip() for s in ddl.split(";") if s.strip()]:
                conn.execute(stmt)
            for idx, (tname, tdf) in enumerate(frames.items()):
                if force_fail_after_first and idx >= 1:
                    raise RuntimeError("Forced transactional rollback test failure.")
                cols = [f'"{c}"' for c in tdf.columns]
                placeholders = ", ".join(["?"] * len(cols))
                sql = f'INSERT INTO "{infer._safe_ident(tname)}" ({", ".join(cols)}) VALUES ({placeholders})'
                rows = [
                    tuple(None if (isinstance(v, float) and pd.isna(v)) else v for v in row)
                    for row in tdf.itertuples(index=False, name=None)
                ]
                conn.executemany(sql, rows)
                counts[tname] = len(rows)
            conn.commit()
        except Exception as exc:
            conn.rollback()
            status = "rolled_back"
            err_msg = str(exc)
            counts = {}
        finally:
            conn.close()
    elif target_type in {"postgresql", "postgres"}:
        eng = create_engine(target_url, pool_pre_ping=True)
        try:
            with eng.begin() as conn:
                for stmt in [s.strip() for s in ddl.split(";") if s.strip()]:
                    conn.execute(text(stmt))
                for idx, (tname, tdf) in enumerate(frames.items()):
                    if force_fail_after_first and idx >= 1:
                        raise RuntimeError("Forced transactional rollback test failure.")
                    tdf.to_sql(infer._safe_ident(tname), conn, schema=target_schema, if_exists="append", index=False)
                    counts[tname] = int(len(tdf))
        except Exception as exc:
            status = "rolled_back"
            err_msg = str(exc)
            counts = {}
        finally:
            eng.dispose()
    else:
        raise ValueError(f"Unsupported transactional target_type '{target_type}'. Use 'postgresql' or 'sqlite'.")

    mat = HartsDbMaterialization(
        organization_id=org_id,
        proposal_id=prop.id,
        dataset_id=ds.id,
        target_type=target_type,
        target_schema=target_schema,
        idempotency_key=idem,
        table_row_counts_json=counts,
        rejected_count=len(rejected),
        status=status,
        error=err_msg,
        executed_by=user_id,
    )
    db.add(mat)
    if status == "committed":
        prop.status = "executed"
        db.add(
            HartsLineageEdge(
                organization_id=org_id,
                source_dataset_id=ds.id,
                target_dataset_id=ds.id,
                operation=f"materialize_{target_type}",
                details_json={"proposal_id": prop.id, "counts": counts, "rejected": len(rejected)},
            )
        )
    db.flush()
    return mat
