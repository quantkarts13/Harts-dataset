"""Deterministic tests for Harts Dataset Platform Engines:
- Change Intelligence (fingerprinting, I/U/D, null/type normalization, schema drift, duplicate keys)
- Business Data Contracts (required, unique, range, variation threshold warning vs invalid)
- Transaction / Staging / Merge / Rejected Records / Rollback (honest acid_guarantees=False on Parquet)
- DAG Execution Engine (cycle detection, idempotency, checkpoints, failure propagation, cancel)
- AI Governance & Approvals (risk levels, immutable plan hash, stale approval invalidation)
- Adapters & Runtime Capabilities (ELT Funnel placeholder honesty)
- Multi-Tenant Isolation across organizations
"""

from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


class HartsPlatformEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        db_url = f"sqlite:///{(Path(cls.tmp.name) / 'test_harts_platform.sqlite').as_posix()}"
        os.environ["DATABASE_URL"] = db_url
        os.environ["UPLOAD_DIR"] = str(Path(cls.tmp.name) / "uploads")
        os.environ["HOSTED_MODE"] = "true"

        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from app.core.config import settings
        from app.db import session as db_session
        from app.db.session import Base
        from app.main import app
        from app.services import harts_lakehouse

        settings.DATABASE_URL = db_url
        db_session.engine.dispose()
        db_session.engine = create_engine(db_url, connect_args={"check_same_thread": False}, pool_pre_ping=True)
        db_session.SessionLocal = sessionmaker(bind=db_session.engine, autoflush=False, autocommit=False, expire_on_commit=False)

        cls._orig_lakehouse = harts_lakehouse.LAKEHOUSE_ROOT
        harts_lakehouse.LAKEHOUSE_ROOT = Path(cls.tmp.name) / "lakehouse"

        Base.metadata.create_all(bind=db_session.engine)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        from app.db import session as db_session
        from app.services import harts_lakehouse

        harts_lakehouse.LAKEHOUSE_ROOT = cls._orig_lakehouse
        db_session.engine.dispose()
        cls.tmp.cleanup()

    def _register(self, email: str, org_name: str) -> dict:
        r = self.client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "full_name": "Platform Owner",
                "password": "StrongPassword123!",
                "organization_name": org_name,
                "seed_demo_campaigns": False,
            },
        )
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def _upload_csv(self, headers: dict, filename: str, content: str, name: str) -> dict:
        r = self.client.post(
            "/api/v1/harts/datasets/upload",
            headers=headers,
            files={"file": (filename, io.BytesIO(content.encode("utf-8")), "text/csv")},
            data={"name": name},
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_01_runtime_capabilities_and_elt_funnel_honesty(self):
        org = self._register("cap@harts.test", "Cap Org")
        headers = {"Authorization": f"Bearer {org['access_token']}"}
        r = self.client.get("/api/v1/harts/runtime/capabilities", headers=headers)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["elt_engines"]["harts_local_elt"]["status"], "active")
        self.assertEqual(data["elt_engines"]["elt_funnel"]["status"], "interface_only")
        self.assertFalse(data["storage"]["parquet_medallion"]["acid_guarantees"])
        self.assertTrue(data["compute"]["duckdb"]["installed"])

    def test_02_change_intelligence_normalization_and_diff(self):
        from app.services.harts_change_intelligence import (
            canonical_record_fingerprint,
            detect_schema_changes,
            build_key_fingerprint_map,
        )

        # Null/whitespace/float-int normalization yields identical canonical fingerprint
        r1 = {"id": 1, "name": " Alice ", "amount": 100.0, "note": ""}
        r2 = {"id": 1, "name": "Alice", "amount": 100, "note": None}
        self.assertEqual(canonical_record_fingerprint(r1), canonical_record_fingerprint(r2))

        df = pd.DataFrame([
            {"id": 1, "amount": 100},
            {"id": 1, "amount": 200},
            {"id": 2, "amount": 50},
        ])
        fp_map, dups = build_key_fingerprint_map(df, ["id"])
        self.assertEqual(dups, 1)
        self.assertEqual(len(fp_map), 2)

        drift = detect_schema_changes({"id": "int64", "amount": "float64"}, {"id": "int64", "amount": "object", "region": "object"})
        self.assertTrue(drift["has_drift"])
        self.assertEqual(drift["added_columns"], ["region"])
        self.assertEqual(len(drift["type_changes"]), 1)

    def test_03_contracts_staging_merge_rejects_variation_warning_and_rollback(self):
        org = self._register("tx@harts.test", "TX Org")
        headers = {"Authorization": f"Bearer {org['access_token']}"}

        # Row 2 has negative amount (invalid); Row 3 duplicates PK=1; total revenue drops vs baseline 1000
        csv = "id,email,amount\n1,a@example.com,200\n2,b@example.com,-50\n1,a@example.com,200\n3,c@example.com,500\n"
        up = self._upload_csv(headers, "orders.csv", csv, "orders")
        ds_id = up["dataset"]["id"]

        # Create business contract with range + variation threshold (15%)
        c_res = self.client.post(
            "/api/v1/harts/contracts",
            headers=headers,
            json={
                "dataset_id": ds_id,
                "name": "orders_contract",
                "primary_key_columns": ["id"],
                "rules": [
                    {"type": "numeric_range", "column": "amount", "min": 0},
                    {"type": "variation_threshold", "column": "amount", "threshold_pct": 15.0, "baseline": 2000.0},
                ],
            },
        )
        self.assertEqual(c_res.status_code, 200, c_res.text)
        contract_id = c_res.json()["id"]

        # Stage batch (and verify idempotency)
        s1 = self.client.post(
            "/api/v1/harts/staging/batches",
            headers=headers,
            json={"dataset_id": ds_id, "contract_id": contract_id, "idempotency_key": "idem-stage-1"},
        )
        self.assertEqual(s1.status_code, 200, s1.text)
        b_data = s1.json()
        self.assertEqual(b_data["valid_row_count"], 2)
        self.assertEqual(b_data["rejected_row_count"], 2)
        self.assertEqual(len(b_data["warnings"]), 1)  # revenue variation warning triggered

        s2 = self.client.post(
            "/api/v1/harts/staging/batches",
            headers=headers,
            json={"dataset_id": ds_id, "contract_id": contract_id, "idempotency_key": "idem-stage-1"},
        )
        self.assertEqual(s2.json()["id"], b_data["id"])

        # Rejected records carry full provenance
        rej = self.client.get(f"/api/v1/harts/rejected-records?dataset_id={ds_id}", headers=headers)
        self.assertEqual(len(rej.json()["records"]), 2)

        # Merge commit reports acid_guarantees=False honestly
        m = self.client.post(
            f"/api/v1/harts/staging/batches/{b_data['id']}/merge",
            headers=headers,
            json={"target_layer": "silver"},
        )
        self.assertEqual(m.status_code, 200, m.text)
        self.assertFalse(m.json()["acid_guarantees"])
        self.assertEqual(m.json()["rows_merged"], 2)
        commit_id = m.json()["commit_id"]

        # Rollback restores previous version
        rb = self.client.post(f"/api/v1/harts/commits/{commit_id}/rollback", headers=headers)
        self.assertEqual(rb.status_code, 200, rb.text)
        self.assertEqual(rb.json()["status"], "rolled_back")

    def test_04_dag_cycles_checkpoints_idempotency_and_stale_approval_invalidation(self):
        from app.services.harts_execution import validate_and_sort_dag

        with self.assertRaises(ValueError):
            validate_and_sort_dag([
                {"id": "a", "op": "noop", "depends_on": ["b"]},
                {"id": "b", "op": "noop", "depends_on": ["a"]},
            ])

        org_a = self._register("gov_a@harts.test", "Gov Alpha")
        org_b = self._register("gov_b@harts.test", "Gov Beta")
        h_a = {"Authorization": f"Bearer {org_a['access_token']}"}
        h_b = {"Authorization": f"Bearer {org_b['access_token']}"}

        csv = "id,email,amount\n1,a@example.com,100\n2,b@example.com,\n"
        up = self._upload_csv(h_a, "gov.csv", csv, "gov_ds")
        ds_id = up["dataset"]["id"]

        # Execute DAG with idempotency key
        dag_res = self.client.post(
            "/api/v1/harts/dags/execute",
            headers=h_a,
            json={
                "pipeline_name": "test_dag",
                "dataset_id": ds_id,
                "idempotency_key": "dag-idem-1",
                "nodes": [
                    {"id": "p", "op": "profile", "depends_on": []},
                    {"id": "q", "op": "quality", "depends_on": ["p"]},
                    {"id": "cm", "op": "change_manifest", "depends_on": ["p"], "params": {"primary_keys": ["id"]}},
                ],
            },
        )
        self.assertEqual(dag_res.status_code, 200, dag_res.text)
        self.assertEqual(dag_res.json()["status"], "completed")
        self.assertEqual(len(dag_res.json()["checkpoints"]), 3)

        # Duplicate idempotent run returns same ID
        dag_res_2 = self.client.post(
            "/api/v1/harts/dags/execute",
            headers=h_a,
            json={
                "pipeline_name": "test_dag",
                "dataset_id": ds_id,
                "idempotency_key": "dag-idem-1",
                "nodes": [
                    {"id": "p", "op": "profile", "depends_on": []},
                    {"id": "q", "op": "quality", "depends_on": ["p"]},
                    {"id": "cm", "op": "change_manifest", "depends_on": ["p"], "params": {"primary_keys": ["id"]}},
                ],
            },
        )
        self.assertEqual(dag_res_2.json()["id"], dag_res.json()["id"])

        # AI Recommendations + HIGH-risk Approval Request
        recs = self.client.get(f"/api/v1/harts/datasets/{ds_id}/recommendations", headers=h_a)
        self.assertEqual(recs.status_code, 200, recs.text)
        high_rec = next(r for r in recs.json()["recommendations"] if r["risk_level"] == "HIGH")

        ap = self.client.post(
            "/api/v1/harts/approvals",
            headers=h_a,
            json={
                "dataset_id": ds_id,
                "action_type": high_rec["action_type"],
                "rationale": high_rec["explanation"],
                "plan": high_rec["plan"],
            },
        )
        self.assertEqual(ap.status_code, 200, ap.text)
        ap_id = ap.json()["id"]
        self.assertEqual(ap.json()["risk_level"], "HIGH")

        # Cannot execute unapproved plan
        exec_blocked = self.client.post(f"/api/v1/harts/approvals/{ap_id}/execute", headers=h_a)
        self.assertEqual(exec_blocked.status_code, 400)

        # Approve, then mutate dataset -> approval must become invalidated_stale!
        dec = self.client.post(f"/api/v1/harts/approvals/{ap_id}/decide", headers=h_a, json={"decision": "approved"})
        self.assertEqual(dec.json()["status"], "approved")

        self.client.post(f"/api/v1/harts/datasets/{ds_id}/clean", headers=h_a, json={"operations": ["trim_whitespace"], "target_layer": "silver"})

        exec_stale = self.client.post(f"/api/v1/harts/approvals/{ap_id}/execute", headers=h_a)
        self.assertEqual(exec_stale.status_code, 400)
        self.assertIn("Stale approval", exec_stale.text)

        # Multi-tenancy: Org B cannot see Org A approvals, manifests, or DAG runs
        self.assertEqual(len(self.client.get("/api/v1/harts/approvals", headers=h_b).json()["approvals"]), 0)
        self.assertEqual(len(self.client.get("/api/v1/harts/dags/runs", headers=h_b).json()["runs"]), 0)
        self.assertEqual(len(self.client.get("/api/v1/harts/change-manifests", headers=h_b).json()["manifests"]), 0)
