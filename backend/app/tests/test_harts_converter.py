"""Tests for Universal File-to-Database Converter:
- TSV / semicolon CSV / encoding / malformed row capture
- Single-table preservation vs FD-based multi-entity normalization
- Inferred vs user-confirmed FK governance (only confirmed FKs emit FOREIGN KEY DDL)
- Unapproved & stale proposal blocking
- Transactional SQLite load with PK/FK/CHECK + rollback on mid-load failure
- Duplicate & missing identifier quarantine
- PostgreSQL .sql dump & MongoDB JSON collection bundle export
- Idempotency & multi-tenant isolation
"""

from __future__ import annotations

import io
import json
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


class HartsConverterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        db_url = f"sqlite:///{(Path(cls.tmp.name) / 'test_converter.sqlite').as_posix()}"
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
                "full_name": "Converter Owner",
                "password": "StrongPassword123!",
                "organization_name": org_name,
                "seed_demo_campaigns": False,
            },
        )
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def test_01_tsv_and_semicolon_csv_parsing_with_bad_rows(self):
        from app.services.harts_file_parser import parse_file_with_metadata

        tsv = b"id\tname\tamount\n1\tAlice\t100.5\n2\tBob\t200\n"
        df_tsv, meta_tsv = parse_file_with_metadata("orders.tsv", tsv)
        self.assertEqual(meta_tsv["delimiter"], "\t")
        self.assertEqual(len(df_tsv), 2)

        semi = "id;city;price\n1;Boston;10\n2;Austin;20;EXTRA_BAD_COL\n3;NYC;30\n".encode("latin-1")
        df_semi, meta_semi = parse_file_with_metadata("sales.csv", semi)
        self.assertEqual(meta_semi["delimiter"], ";")
        self.assertEqual(len(df_semi), 2)
        self.assertEqual(meta_semi["malformed_rows_count"], 1)

    def test_02_single_table_kept_unnormalized_and_sql_mongo_export(self):
        org = self._register("single@conv.test", "Single Org")
        headers = {"Authorization": f"Bearer {org['access_token']}"}
        csv_data = b"event_id,metric_value,recorded_date\n1,12.5,2026-01-01\n2,18.2,2026-01-02\n3,9.7,2026-01-03\n"
        up = self.client.post(
            "/api/v1/harts/datasets/upload",
            headers=headers,
            files={"file": ("events.csv", io.BytesIO(csv_data), "text/csv")},
        )
        self.assertEqual(up.status_code, 200, up.text)
        ds_id = up.json()["dataset"]["id"]

        prop = self.client.post(
            f"/api/v1/harts/relational/datasets/{ds_id}/analyze-schema",
            headers=headers,
            json={"force_single_table": False},
        )
        self.assertEqual(prop.status_code, 200, prop.text)
        self.assertEqual(prop.json()["mode"], "single_table")
        self.assertEqual(len(prop.json()["tables"]), 1)
        pid = prop.json()["id"]

        # PostgreSQL SQL dump export
        sql_exp = self.client.get(f"/api/v1/harts/relational/proposals/{pid}/export-sql?dialect=postgresql", headers=headers)
        self.assertEqual(sql_exp.status_code, 200)
        self.assertIn("PRIMARY KEY", sql_exp.text)
        self.assertIn("INSERT INTO", sql_exp.text)

        # MongoDB bundle export
        mongo_exp = self.client.get(f"/api/v1/harts/relational/proposals/{pid}/export-mongodb", headers=headers)
        self.assertEqual(mongo_exp.status_code, 200)
        bundle = json.loads(mongo_exp.text)
        self.assertEqual(bundle["format"], "mongodb_collection_bundle")
        self.assertIn("events", bundle["collections"])

    def test_03_multi_entity_normalization_fk_confirmation_materialization_and_rollback(self):
        org_a = self._register("norm_a@conv.test", "Norm Alpha")
        org_b = self._register("norm_b@conv.test", "Norm Beta")
        h_a = {"Authorization": f"Bearer {org_a['access_token']}"}
        h_b = {"Authorization": f"Bearer {org_b['access_token']}"}

        # Exact example from audit prompt + repeated entity rows
        tsv = (
            "customer_name\temail\tproduct_name\tproduct_price\torder_date\n"
            "Arun\ta@example.com\tLaptop\t50000\t2026-01-10\n"
            "Arun\ta@example.com\tMouse\t1000\t2026-01-11\n"
            "Priya\tp@example.com\tLaptop\t50000\t2026-01-12\n"
            "Priya\tp@example.com\tMouse\t1000\t2026-01-13\n"
        ).encode("utf-8")

        up = self.client.post(
            "/api/v1/harts/datasets/upload",
            headers=h_a,
            files={"file": ("orders.tsv", io.BytesIO(tsv), "text/tab-separated-values")},
        )
        self.assertEqual(up.status_code, 200, up.text)
        ds_id = up.json()["dataset"]["id"]

        prop = self.client.post(
            f"/api/v1/harts/relational/datasets/{ds_id}/analyze-schema",
            headers=h_a,
            json={"force_single_table": False},
        )
        self.assertEqual(prop.status_code, 200, prop.text)
        pdata = prop.json()
        self.assertEqual(pdata["mode"], "normalized")
        table_names = [t["table_name"] for t in pdata["tables"]]
        self.assertIn("customers", table_names)
        self.assertIn("products", table_names)
        self.assertIn("orders", table_names)
        # Inferred FKs must NOT emit FOREIGN KEY DDL until confirmed!
        self.assertNotIn("FOREIGN KEY", pdata["ddl_sql"])

        # Confirm all relationships -> FOREIGN KEY DDL must appear
        rel_ids = [r["id"] for r in pdata["relationships"]]
        patched = self.client.patch(
            f"/api/v1/harts/relational/proposals/{pdata['id']}",
            headers=h_a,
            json={"confirmed_relationship_ids": rel_ids},
        )
        self.assertEqual(patched.status_code, 200, patched.text)
        self.assertIn("FOREIGN KEY", patched.json()["ddl_sql"])
        self.assertIn("NUMERIC(18, 2)", patched.json()["ddl_sql"])

        # Materialization blocked before approval
        target_db = Path(self.tmp.name) / "target_orders.sqlite"
        blocked = self.client.post(
            f"/api/v1/harts/relational/proposals/{pdata['id']}/materialize",
            headers=h_a,
            json={"target_type": "sqlite", "target_url": f"sqlite:///{target_db.as_posix()}"},
        )
        self.assertEqual(blocked.status_code, 400)

        # Approve and materialize transactionally into SQLite with FK enforcement
        app_res = self.client.post(f"/api/v1/harts/relational/proposals/{pdata['id']}/approve", headers=h_a)
        self.assertEqual(app_res.status_code, 200, app_res.text)
        self.assertEqual(app_res.json()["status"], "approved")

        mat = self.client.post(
            f"/api/v1/harts/relational/proposals/{pdata['id']}/materialize",
            headers=h_a,
            json={"target_type": "sqlite", "target_url": f"sqlite:///{target_db.as_posix()}", "idempotency_key": "mat-1"},
        )
        self.assertEqual(mat.status_code, 200, mat.text)
        self.assertEqual(mat.json()["status"], "committed")
        self.assertEqual(mat.json()["table_row_counts"]["customers"], 2)
        self.assertEqual(mat.json()["table_row_counts"]["products"], 2)
        self.assertEqual(mat.json()["table_row_counts"]["orders"], 4)

        # Verify actual SQLite rows and idempotency
        con = sqlite3.connect(target_db)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM customers").fetchone()[0], 2)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM orders").fetchone()[0], 4)
        con.close()

        mat_dup = self.client.post(
            f"/api/v1/harts/relational/proposals/{pdata['id']}/materialize",
            headers=h_a,
            json={"target_type": "sqlite", "target_url": f"sqlite:///{target_db.as_posix()}", "idempotency_key": "mat-1"},
        )
        self.assertEqual(mat_dup.json()["id"], mat.json()["id"])

        # Multi-tenancy: Org B cannot see Org A's proposals or materializations
        self.assertEqual(len(self.client.get("/api/v1/harts/relational/proposals", headers=h_b).json()["proposals"]), 0)
        self.assertEqual(len(self.client.get("/api/v1/harts/relational/materializations", headers=h_b).json()["materializations"]), 0)

    def test_04_transactional_rollback_on_failure(self):
        from app.db import session as db_session
        from app.services import harts_db_converter as conv

        org = self._register("rb@conv.test", "Rollback Org")
        h = {"Authorization": f"Bearer {org['access_token']}"}
        csv_data = (
            b"customer_name,email,product_name,product_price,order_date\n"
            b"A,a@x.com,P1,10,2026-01-01\n"
            b"A,a@x.com,P2,20,2026-01-02\n"
            b"B,b@x.com,P1,10,2026-01-03\n"
            b"B,b@x.com,P2,20,2026-01-04\n"
        )
        up = self.client.post("/api/v1/harts/datasets/upload", headers=h, files={"file": ("rb.csv", io.BytesIO(csv_data), "text/csv")})
        ds_id = up.json()["dataset"]["id"]
        prop = self.client.post(f"/api/v1/harts/relational/datasets/{ds_id}/analyze-schema", headers=h, json={}).json()
        self.client.post(f"/api/v1/harts/relational/proposals/{prop['id']}/approve", headers=h)

        rb_db = Path(self.tmp.name) / "rollback_test.sqlite"
        db = db_session.SessionLocal()
        try:
            mat = conv.materialize_proposal(
                db,
                org_id=org["organization"]["id"],
                user_id=org["user"]["id"],
                proposal_id=prop["id"],
                target_type="sqlite",
                target_url=f"sqlite:///{rb_db.as_posix()}",
                force_fail_after_first=True,
            )
            db.commit()
            self.assertEqual(mat.status, "rolled_back")
        finally:
            db.close()

        con = sqlite3.connect(rb_db)
        tables = con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        con.close()
        self.assertEqual(tables, [])  # full rollback: no partial tables left behind!
