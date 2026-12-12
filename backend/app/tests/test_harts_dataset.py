"""Tests for Harts Dataset: Lakehouse (Bronze/Silver/Gold), Quality, Security/Quarantine, Privacy, DuckDB Warehouse, 21-Agent Orchestrator & Tenant Isolation."""

from __future__ import annotations

import io
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient


BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


class HartsDatasetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        db_url = f"sqlite:///{(Path(cls.tmp.name) / 'test_harts.sqlite').as_posix()}"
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
        from app.db.session import engine
        from app.services import harts_lakehouse

        harts_lakehouse.LAKEHOUSE_ROOT = cls._orig_lakehouse
        engine.dispose()
        cls.tmp.cleanup()

    def _register(self, email: str, org_name: str) -> dict:
        r = self.client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "full_name": "Harts Owner",
                "password": "StrongPassword123!",
                "organization_name": org_name,
                "seed_demo_campaigns": False,
            },
        )
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def test_01_source_discovery_ingestion_and_credential_protection(self):
        reg = self._register("eng@harts1.test", "Harts Org One")
        headers = {"Authorization": f"Bearer {reg['access_token']}"}

        # Create a sample SQLite DB to discover and ingest
        ext_db = Path(self.tmp.name) / "ext_orders.sqlite"
        con = sqlite3.connect(ext_db)
        con.execute("CREATE TABLE orders (order_id INT, customer_id INT, amount REAL)")
        con.execute("INSERT INTO orders VALUES (1, 101, 250.0), (2, 102, 400.5)")
        con.commit()
        con.close()

        src = self.client.post(
            "/api/v1/harts/sources",
            headers=headers,
            json={
                "name": "Orders DB",
                "connector_type": "sqlite",
                "config": {"path": str(ext_db)},
                "credentials": {"password": "super-secret-password"},
            },
        )
        self.assertEqual(src.status_code, 200, src.text)
        src_data = src.json()
        self.assertTrue(src_data["has_credentials"])
        self.assertNotIn("super-secret-password", src.text)

        tested = self.client.post(f"/api/v1/harts/sources/{src_data['id']}/test", headers=headers)
        self.assertEqual(tested.status_code, 200, tested.text)
        self.assertTrue(tested.json()["discovery"]["connected"])
        self.assertIn("orders", tested.json()["discovery"]["tables"])

        ing = self.client.post(
            f"/api/v1/harts/sources/{src_data['id']}/ingest",
            headers=headers,
            json={"table_name": "orders", "dataset_name": "orders_from_sqlite"},
        )
        self.assertEqual(ing.status_code, 200, ing.text)
        self.assertEqual(ing.json()["dataset"]["current_layer"], "bronze")
        self.assertEqual(ing.json()["dataset"]["row_count"], 2)

    def test_02_medallion_pipeline_quality_security_privacy_warehouse_and_rollback(self):
        reg = self._register("lead@harts2.test", "Harts Org Two")
        headers = {"Authorization": f"Bearer {reg['access_token']}"}

        # 15 rows including whitespace, duplicate, missing value, negative amount, outlier, and PII email
        rows = [
            "tx_id,customer_id,email,amount,region",
            "1,10,alice@example.com,120.0, north ",
            "2,11,bob@example.com,135.0,south",
            "2,11,bob@example.com,135.0,south",
            "3,12,carol@example.com,,east",
            "4,13,dave@example.com,-50.0,west",
            "5,14,eve@example.com,110.0,north",
            "6,15,frank@example.com,115.0,south",
            "7,16,grace@example.com,122.0,east",
            "8,17,heidi@example.com,118.0,west",
            "9,18,ivan@example.com,125.0,north",
            "10,19,judy@example.com,130.0,south",
            "11,20,mallory@example.com,128.0,east",
            "12,21,niaj@example.com,132.0,west",
            "13,22,olivia@example.com,99999.0,north",
            "14,23,peggy@example.com,121.0,south",
        ]
        csv_bytes = "\n".join(rows).encode("utf-8")

        up = self.client.post(
            "/api/v1/harts/datasets/upload",
            headers=headers,
            files={"file": ("transactions.csv", io.BytesIO(csv_bytes), "text/csv")},
            data={"name": "transactions"},
        )
        self.assertEqual(up.status_code, 200, up.text)
        ds_id = up.json()["dataset"]["id"]
        bronze_ver_id = up.json()["version"]["id"]
        self.assertEqual(len(up.json()["version"]["checksum_sha256"]), 64)

        # Profile
        prof = self.client.post(f"/api/v1/harts/datasets/{ds_id}/profile", headers=headers)
        self.assertEqual(prof.status_code, 200, prof.text)
        self.assertEqual(prof.json()["summary"]["duplicate_rows"], 1)

        # 8-Dim Quality
        qual = self.client.post(f"/api/v1/harts/datasets/{ds_id}/quality", headers=headers)
        self.assertEqual(qual.status_code, 200, qual.text)
        self.assertEqual(len(qual.json()["dimensions"]), 8)
        self.assertLess(qual.json()["overall_score"], 100.0)

        # Security scan + Quarantine (never auto-deletes records)
        sec = self.client.post(f"/api/v1/harts/datasets/{ds_id}/security-scan", headers=headers)
        self.assertEqual(sec.status_code, 200, sec.text)
        self.assertGreaterEqual(sec.json()["findings_count"], 2)
        self.assertGreaterEqual(sec.json()["quarantined_count"], 1)

        # Privacy PII scan & masking
        priv = self.client.post(
            f"/api/v1/harts/datasets/{ds_id}/privacy-scan",
            headers=headers,
            json={"apply_masking": True},
        )
        self.assertEqual(priv.status_code, 200, priv.text)
        self.assertTrue(priv.json()["pii_detected"])
        self.assertIsNotNone(priv.json()["masked_version_id"])

        # Clean to Silver
        cln = self.client.post(
            f"/api/v1/harts/datasets/{ds_id}/clean",
            headers=headers,
            json={"operations": ["trim_whitespace", "deduplicate", "impute_missing"], "target_layer": "silver"},
        )
        self.assertEqual(cln.status_code, 200, cln.text)
        self.assertEqual(cln.json()["after"]["duplicate_rows"], 0)
        self.assertEqual(cln.json()["after"]["missing_cells"], 0)

        # Publish to DuckDB Warehouse
        pub = self.client.post(
            "/api/v1/harts/warehouse/publish",
            headers=headers,
            json={"dataset_id": ds_id, "table_name": "fact_transactions", "model_type": "fact"},
        )
        self.assertEqual(pub.status_code, 200, pub.text)

        # Read-only SELECT passes; DROP TABLE is blocked
        q_ok = self.client.post(
            "/api/v1/harts/warehouse/query",
            headers=headers,
            json={"sql": "SELECT COUNT(*) AS cnt FROM fact_transactions", "limit": 10},
        )
        self.assertEqual(q_ok.status_code, 200, q_ok.text)
        self.assertEqual(q_ok.json()["rows"][0]["cnt"], 14)

        q_bad = self.client.post(
            "/api/v1/harts/warehouse/query",
            headers=headers,
            json={"sql": "DROP TABLE fact_transactions", "limit": 10},
        )
        self.assertEqual(q_bad.status_code, 400)

        # Rollback to Bronze snapshot
        rb = self.client.post(
            f"/api/v1/harts/datasets/{ds_id}/rollback",
            headers=headers,
            json={"target_version_id": bronze_ver_id},
        )
        self.assertEqual(rb.status_code, 200, rb.text)
        self.assertEqual(rb.json()["layer"], "bronze")

        # Export CSV
        exp = self.client.get(f"/api/v1/harts/datasets/{ds_id}/export?fmt=csv", headers=headers)
        self.assertEqual(exp.status_code, 200)
        self.assertIn("customer_id", exp.text)

    def test_03_join_21_agent_orchestrator_and_tenant_isolation(self):
        org_a = self._register("a@harts3.test", "Harts Alpha")
        org_b = self._register("b@harts3.test", "Harts Beta")
        h_a = {"Authorization": f"Bearer {org_a['access_token']}"}
        h_b = {"Authorization": f"Bearer {org_b['access_token']}"}

        cust_csv = b"customer_id,segment\n101,Enterprise\n102,SMB\n"
        tx_csv = b"tx_id,customer_id,amount\n1,101,500\n2,102,150\n"

        d1 = self.client.post(
            "/api/v1/harts/datasets/upload",
            headers=h_a,
            files={"file": ("customers.csv", io.BytesIO(cust_csv), "text/csv")},
        ).json()["dataset"]["id"]
        d2 = self.client.post(
            "/api/v1/harts/datasets/upload",
            headers=h_a,
            files={"file": ("tx.csv", io.BytesIO(tx_csv), "text/csv")},
        ).json()["dataset"]["id"]

        # Integration join
        joined = self.client.post(
            "/api/v1/harts/datasets/integrate",
            headers=h_a,
            json={"left_dataset_id": d1, "right_dataset_id": d2, "join_type": "inner", "output_name": "cust_tx"},
        )
        self.assertEqual(joined.status_code, 200, joined.text)
        self.assertEqual(joined.json()["used_join_key"], "customer_id")

        # 21-Agent Catalog check
        cat = self.client.get("/api/v1/harts/agents/catalog", headers=h_a)
        self.assertEqual(cat.status_code, 200)
        self.assertEqual(cat.json()["total_agents"], 21)

        # Central Orchestrator with approval gate
        orch = self.client.post(
            "/api/v1/harts/orchestrate",
            headers=h_a,
            json={
                "instruction": "Analyze quality, detect suspicious anomalies, clean to silver, and publish to warehouse",
                "dataset_ids": [d2],
                "auto_approve": False,
            },
        )
        self.assertEqual(orch.status_code, 200, orch.text)
        self.assertEqual(orch.json()["status"], "awaiting_approval")

        run_id = orch.json()["id"]
        approved = self.client.post(f"/api/v1/harts/orchestrate/runs/{run_id}/approve", headers=h_a)
        self.assertEqual(approved.status_code, 200, approved.text)
        self.assertEqual(approved.json()["status"], "completed")
        self.assertTrue(approved.json()["governance_eval"]["policy_compliant"])

        # Tenant Isolation: Org B cannot access Org A dataset or overview
        b_detail = self.client.get(f"/api/v1/harts/datasets/{d1}", headers=h_b)
        self.assertEqual(b_detail.status_code, 404)
        b_list = self.client.get("/api/v1/harts/datasets", headers=h_b)
        self.assertEqual(len(b_list.json()["datasets"]), 0)
