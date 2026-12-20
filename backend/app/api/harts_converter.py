"""API Router for Universal File-to-Database Conversion (CSV/TSV/Excel/JSON/Parquet -> PostgreSQL/SQLite/SQL/MongoDB)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.permissions import AuthContext, require_permission
from ..db.session import get_db
from ..models.harts_entities import HartsDbMaterialization, HartsRelationalProposal
from ..services import harts_db_converter as conv

router = APIRouter(prefix="/harts/relational", tags=["Harts File-to-DB Converter"])


class AnalyzeSchemaRequest(BaseModel):
    force_single_table: bool = False


class UpdateProposalRequest(BaseModel):
    confirmed_relationship_ids: list[str] = Field(default_factory=list)
    rejected_relationship_ids: list[str] = Field(default_factory=list)


class MaterializeRequest(BaseModel):
    target_type: str = Field(..., pattern="^(postgresql|postgres|sqlite)$")
    target_url: str = Field(..., min_length=5)
    target_schema: str | None = None
    idempotency_key: str | None = None


def _serialize_proposal(p: HartsRelationalProposal) -> dict[str, Any]:
    return {
        "id": p.id,
        "dataset_id": p.dataset_id,
        "dataset_version_id": p.dataset_version_id,
        "mode": p.mode,
        "tables": p.proposed_tables_json,
        "relationships": p.relationships_json,
        "candidate_keys": p.candidate_keys_json,
        "rationale": p.rationale,
        "ddl_sql": p.ddl_sql,
        "plan_hash": p.plan_hash,
        "status": p.status,
        "created_at": p.created_at.isoformat(),
        "approved_at": p.approved_at.isoformat() if p.approved_at else None,
    }


@router.post("/datasets/{dataset_id}/analyze-schema")
def analyze_schema(
    dataset_id: str,
    payload: AnalyzeSchemaRequest,
    ctx: AuthContext = Depends(require_permission("agent:run")),
    db: Session = Depends(get_db),
):
    try:
        prop = conv.create_relational_proposal(
            db,
            org_id=ctx.organization.id,
            user_id=ctx.user.id,
            dataset_id=dataset_id,
            force_single_table=payload.force_single_table,
        )
        db.commit()
        return _serialize_proposal(prop)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/proposals")
def list_proposals(
    dataset_id: str | None = Query(default=None),
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    q = db.query(HartsRelationalProposal).filter(HartsRelationalProposal.organization_id == ctx.organization.id)
    if dataset_id:
        q = q.filter(HartsRelationalProposal.dataset_id == dataset_id)
    rows = q.order_by(HartsRelationalProposal.created_at.desc()).limit(50).all()
    return {"proposals": [_serialize_proposal(r) for r in rows]}


@router.patch("/proposals/{proposal_id}")
def patch_proposal(
    proposal_id: str,
    payload: UpdateProposalRequest,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
):
    try:
        prop = conv.update_proposal_relationships(
            db,
            org_id=ctx.organization.id,
            proposal_id=proposal_id,
            confirmed_relationship_ids=payload.confirmed_relationship_ids,
            rejected_relationship_ids=payload.rejected_relationship_ids,
        )
        db.commit()
        return _serialize_proposal(prop)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/proposals/{proposal_id}/approve")
def approve_proposal(
    proposal_id: str,
    ctx: AuthContext = Depends(require_permission("agent:approve")),
    db: Session = Depends(get_db),
):
    try:
        prop = conv.approve_relational_proposal(
            db,
            org_id=ctx.organization.id,
            user_id=ctx.user.id,
            proposal_id=proposal_id,
        )
        db.commit()
        return _serialize_proposal(prop)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/proposals/{proposal_id}/export-sql")
def export_sql(
    proposal_id: str,
    dialect: str = Query(default="postgresql"),
    schema_name: str | None = Query(default=None),
    ctx: AuthContext = Depends(require_permission("report:export")),
    db: Session = Depends(get_db),
):
    try:
        content, filename = conv.export_sql_dump(
            db,
            org_id=ctx.organization.id,
            proposal_id=proposal_id,
            dialect=dialect,
            schema_name=schema_name,
        )
        return Response(
            content=content,
            media_type="application/sql",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/proposals/{proposal_id}/export-mongodb")
def export_mongodb(
    proposal_id: str,
    ctx: AuthContext = Depends(require_permission("report:export")),
    db: Session = Depends(get_db),
):
    try:
        content, filename = conv.export_mongodb_bundle(
            db,
            org_id=ctx.organization.id,
            proposal_id=proposal_id,
        )
        return Response(
            content=content,
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/proposals/{proposal_id}/materialize")
def materialize(
    proposal_id: str,
    payload: MaterializeRequest,
    ctx: AuthContext = Depends(require_permission("agent:approve")),
    db: Session = Depends(get_db),
):
    try:
        mat = conv.materialize_proposal(
            db,
            org_id=ctx.organization.id,
            user_id=ctx.user.id,
            proposal_id=proposal_id,
            target_type=payload.target_type,
            target_url=payload.target_url,
            target_schema=payload.target_schema,
            idempotency_key=payload.idempotency_key,
        )
        db.commit()
        return {
            "id": mat.id,
            "proposal_id": mat.proposal_id,
            "target_type": mat.target_type,
            "target_schema": mat.target_schema,
            "table_row_counts": mat.table_row_counts_json,
            "rejected_count": mat.rejected_count,
            "status": mat.status,
            "error": mat.error,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/materializations")
def list_materializations(
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(HartsDbMaterialization)
        .filter(HartsDbMaterialization.organization_id == ctx.organization.id)
        .order_by(HartsDbMaterialization.created_at.desc())
        .limit(50)
        .all()
    )
    return {
        "materializations": [
            {
                "id": m.id,
                "proposal_id": m.proposal_id,
                "dataset_id": m.dataset_id,
                "target_type": m.target_type,
                "target_schema": m.target_schema,
                "table_row_counts": m.table_row_counts_json,
                "rejected_count": m.rejected_count,
                "status": m.status,
                "error": m.error,
                "created_at": m.created_at.isoformat(),
            }
            for m in rows
        ]
    }
