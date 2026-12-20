"""Harts Deterministic DAG Execution Engine.

Supports:
- DAG validation & cycle detection (Kahn's topological sort)
- Versioned DAG definitions & task dependency resolution
- Task idempotency keys & duplicate-delivery suppression
- Retry policies with bounded exponential backoff
- Checkpointing after each node so interrupted runs can resume without repeating completed work
- Explicit cancellation
- Adapter dispatch through HartsLocalELTEngine
"""

from __future__ import annotations

import hashlib
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..models.harts_entities import HartsDagExecution
from . import harts_adapters as adapters
from . import harts_change_intelligence as ci
from . import harts_lakehouse as lh
from . import harts_transaction as tx


def validate_and_sort_dag(nodes: list[dict[str, Any]]) -> list[str]:
    """Validate node IDs, dependency references, and detect cycles. Returns topological order."""
    if not nodes:
        raise ValueError("DAG must contain at least one node.")
    node_ids = [str(n.get("id", "")).strip() for n in nodes]
    if any(not nid for nid in node_ids):
        raise ValueError("Every DAG node must have a non-empty 'id'.")
    if len(set(node_ids)) != len(node_ids):
        raise ValueError("Duplicate DAG node IDs detected.")

    id_set = set(node_ids)
    in_degree: dict[str, int] = {nid: 0 for nid in node_ids}
    adj: dict[str, list[str]] = {nid: [] for nid in node_ids}

    for node in nodes:
        nid = str(node["id"])
        for dep in node.get("depends_on", []) or []:
            dep_id = str(dep)
            if dep_id not in id_set:
                raise ValueError(f"Node '{nid}' depends on unknown node '{dep_id}'.")
            if dep_id == nid:
                raise ValueError(f"Cycle detected: node '{nid}' depends on itself.")
            adj[dep_id].append(nid)
            in_degree[nid] += 1

    q = deque(nid for nid in node_ids if in_degree[nid] == 0)
    order: list[str] = []
    while q:
        curr = q.popleft()
        order.append(curr)
        for nxt in adj[curr]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                q.append(nxt)

    if len(order) != len(node_ids):
        raise ValueError("Cycle detected in DAG dependencies.")
    return order


def execute_dag(
    db: Session,
    *,
    org_id: str,
    user_id: str,
    pipeline_name: str,
    nodes: list[dict[str, Any]],
    dataset_id: str | None = None,
    dag_version: int = 1,
    idempotency_key: str | None = None,
    max_retries: int = 2,
    resume_run_id: str | None = None,
) -> HartsDagExecution:
    """Execute or resume a validated DAG deterministically with checkpoints and retries."""
    order = validate_and_sort_dag(nodes)
    node_map = {str(n["id"]): n for n in nodes}

    if resume_run_id:
        run = (
            db.query(HartsDagExecution)
            .filter(HartsDagExecution.id == resume_run_id, HartsDagExecution.organization_id == org_id)
            .first()
        )
        if not run:
            raise ValueError("DAG execution not found for this organization.")
        if run.cancelled:
            raise ValueError("Cannot resume a cancelled DAG execution.")
        task_states = dict(run.task_states_json or {})
        checkpoints = dict(run.checkpoint_json or {})
    else:
        idem = idempotency_key or hashlib.sha256(
            f"{org_id}:{pipeline_name}:v{dag_version}:{dataset_id or 'none'}:{','.join(order)}".encode("utf-8")
        ).hexdigest()[:32]
        existing = (
            db.query(HartsDagExecution)
            .filter(
                HartsDagExecution.organization_id == org_id,
                HartsDagExecution.idempotency_key == idem,
                HartsDagExecution.status == "completed",
            )
            .first()
        )
        if existing:
            return existing

        engine = adapters.HartsLocalELTEngine()
        sub = engine.submit(idem, {"organization_id": org_id, "nodes": nodes})
        if sub.status == "failed":
            raise ValueError(sub.error or "ELT engine rejected configuration.")

        task_states = {nid: {"status": "pending", "attempts": 0} for nid in order}
        checkpoints = {}
        run = HartsDagExecution(
            organization_id=org_id,
            dataset_id=dataset_id,
            pipeline_name=pipeline_name,
            dag_version=dag_version,
            idempotency_key=idem,
            engine_name=engine.engine_name,
            dag_definition_json=nodes,
            execution_order_json=order,
            task_states_json=task_states,
            checkpoint_json=checkpoints,
            status="running",
            created_by=user_id,
        )
        db.add(run)
        db.flush()

    bounded_retries = max(0, min(int(max_retries), 4))
    for nid in order:
        if run.cancelled:
            run.status = "cancelled"
            db.flush()
            return run
        if checkpoints.get(nid, {}).get("status") == "completed":
            # Resume skip: already checkpointed
            continue

        node = node_map[nid]
        deps = node.get("depends_on", []) or []
        if any(task_states.get(d, {}).get("status") != "completed" for d in deps):
            task_states[nid] = {"status": "skipped_dependency_failed", "attempts": 0}
            run.status = "failed"
            run.error = f"Dependency failed before node '{nid}'"
            run.task_states_json = task_states
            run.checkpoint_json = checkpoints
            db.flush()
            return run

        attempts = 0
        last_err: str | None = None
        while attempts <= bounded_retries:
            attempts += 1
            t0 = time.perf_counter()
            try:
                result = _run_node_op(db, org_id=org_id, user_id=user_id, dataset_id=dataset_id, node=node)
                dur_ms = round((time.perf_counter() - t0) * 1000, 2)
                task_states[nid] = {"status": "completed", "attempts": attempts, "duration_ms": dur_ms, "result": result}
                checkpoints[nid] = {"status": "completed", "at": datetime.now(timezone.utc).isoformat()}
                last_err = None
                break
            except Exception as exc:
                last_err = str(exc)
                if attempts <= bounded_retries:
                    time.sleep(min(0.05 * (2 ** (attempts - 1)), 0.4))

        if last_err is not None:
            task_states[nid] = {"status": "failed", "attempts": attempts, "error": last_err}
            run.status = "failed"
            run.error = f"Node '{nid}' failed after {attempts} attempt(s): {last_err}"
            run.task_states_json = task_states
            run.checkpoint_json = checkpoints
            db.flush()
            return run

        run.task_states_json = dict(task_states)
        run.checkpoint_json = dict(checkpoints)
        db.flush()

    run.status = "completed"
    run.error = None
    run.completed_at = datetime.now(timezone.utc)
    db.flush()
    return run


def cancel_dag_execution(db: Session, *, org_id: str, run_id: str) -> HartsDagExecution:
    run = (
        db.query(HartsDagExecution)
        .filter(HartsDagExecution.id == run_id, HartsDagExecution.organization_id == org_id)
        .first()
    )
    if not run:
        raise ValueError("DAG execution not found for this organization.")
    run.cancelled = True
    if run.status in {"pending", "running"}:
        run.status = "cancelled"
    db.flush()
    return run


def _run_node_op(
    db: Session,
    *,
    org_id: str,
    user_id: str,
    dataset_id: str | None,
    node: dict[str, Any],
) -> dict[str, Any]:
    op = str(node.get("op", "")).lower()
    params = node.get("params") or {}
    if op == "noop":
        return {"ok": True, "op": "noop"}
    if op == "fail_once_test":
        # Deterministic hook reserved for tests via params.fail_always
        if params.get("fail_always"):
            raise RuntimeError("Forced deterministic test failure.")
        return {"ok": True}
    if not dataset_id:
        raise ValueError(f"dataset_id required for op '{op}'.")
    if op == "profile":
        rep = lh.profile_dataset(db, org_id=org_id, dataset_id=dataset_id)
        return {"report_id": rep.id, "completeness_pct": rep.summary_json.get("completeness_pct")}
    if op == "quality":
        qa = lh.assess_data_quality(db, org_id=org_id, dataset_id=dataset_id)
        return {"assessment_id": qa.id, "overall_score": qa.overall_score}
    if op == "change_manifest":
        pks = params.get("primary_keys") or []
        m = ci.compute_change_manifest(
            db,
            org_id=org_id,
            dataset_id=dataset_id,
            primary_keys=pks,
            watermark_column=params.get("watermark_column"),
        )
        return {
            "manifest_id": m.id,
            "inserted": m.inserted_count,
            "updated": m.updated_count,
            "deleted": m.deleted_count,
            "unchanged": m.unchanged_count,
        }
    if op == "stage":
        b = tx.stage_dataset_batch(
            db,
            org_id=org_id,
            user_id=user_id,
            dataset_id=dataset_id,
            contract_id=params.get("contract_id"),
            pipeline_identifier=node.get("id", "dag_stage"),
        )
        return {"batch_id": b.id, "valid": b.valid_row_count, "rejected": b.rejected_row_count}
    if op == "clean":
        res = lh.clean_dataset(
            db,
            org_id=org_id,
            dataset_id=dataset_id,
            user_id=user_id,
            operations=params.get("operations", ["trim_whitespace", "deduplicate", "impute_missing"]),
            target_layer=params.get("target_layer", "silver"),
        )
        return {"version_id": res["version"].id, "after_rows": res["after"]["rows"]}
    if op == "warehouse":
        ds, _ = lh.get_dataset_and_version(db, org_id, dataset_id)
        tbl = lh.publish_to_warehouse(
            db,
            org_id=org_id,
            dataset_id=dataset_id,
            table_name=params.get("table_name", f"fact_{ds.name}"),
            model_type=params.get("model_type", "fact"),
        )
        return {"table_name": tbl.table_name, "row_count": tbl.row_count}
    raise ValueError(f"Unsupported DAG node op '{op}'.")
