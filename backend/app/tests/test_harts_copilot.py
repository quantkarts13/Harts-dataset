"""Tests for Harts Copilot (Hybrid Gemini + Local Ollama + Deterministic Fallback, Human-in-the-Loop).

Covers:
1. auto routing chain: Gemini (mocked) -> Ollama (mocked) -> deterministic fallback with honest provider_used
2. schema_only PII scrubbing (emails, phones, secrets, raw sample rows stripped)
3. /suggest is strictly read-only (zero dataset mutations)
4. gemini mode errors cleanly without GEMINI_API_KEY; ollama mode never calls Gemini
5. Edit & Accept recomputes plan_hash, executes deterministically, logs audit, and supports rollback
6. Stale-plan guard invalidates plans when dataset version changes before accept
7. Cross-tenant isolation across organizations
"""

from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


class HartsCopilotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        db_url = f"sqlite:///{(Path(cls.tmp.name) / 'test_copilot.sqlite').as_posix()}"
        os.environ["DATABASE_URL"] = db_url
        os.environ["UPLOAD_DIR"] = str(Path(cls.tmp.name) / "uploads")
        os.environ["HOSTED_MODE"] = "false"

        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from app.core.config import settings
        from app.db import session as db_session
        from app.db.session import Base
        from app.main import app
        from app.services import harts_lakehouse

        settings.DATABASE_URL = db_url
        settings.GEMINI_API_KEY = ""
        settings.HOSTED_MODE = False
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
                "full_name": "Copilot Owner",
                "password": "StrongPassword123!",
                "organization_name": org_name,
                "seed_demo_campaigns": False,
            },
        )
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def test_01_pii_scrubber_and_routing_chain(self):
        from app.core.config import settings
        from app.services import harts_llm_router as router

        dirty = {
            "dataset_name": "orders",
            "password": "secret!",
            "api_key": "abc",
            "sample_rows": [{"email": "alice@example.com"}],
            "note": "Contact bob@corp.com or +1-555-234-5678",
        }
        cleaned = router.sanitize_context_for_cloud(dirty, schema_only=True)
        self.assertNotIn("password", cleaned)
        self.assertNotIn("api_key", cleaned)
        self.assertNotIn("sample_rows", cleaned)
        self.assertNotIn("bob@corp.com", cleaned["note"])
        self.assertIn("[REDACTED_EMAIL]", cleaned["note"])
        self.assertIn("[REDACTED_PHONE]", cleaned["note"])

        # 1. gemini mode without key raises ValueError
        settings.GEMINI_API_KEY = ""
        with self.assertRaises(ValueError):
            router.generate_suggestion("clean data", dirty, mode_override="gemini")

        # 2. auto with Gemini mocked uses gemini
        settings.GEMINI_API_KEY = "fake-test-key"
        fake_resp = router.CopilotLLMResponse(
            summary="Clean whitespace",
            rationale="Gemini advice",
            action_type="cleaning",
            action_payload={"operations": ["trim_whitespace"], "target_layer": "silver"},
        )
        with patch.object(router, "_call_gemini", return_value=fake_resp):
            out = router.generate_suggestion("clean", dirty, schema_only=True, mode_override="auto")
            self.assertEqual(out["provider_used"], "gemini")

        # 3. ollama mode NEVER calls Gemini
        with patch.object(router, "_call_gemini") as gem_spy, patch.object(router, "_call_ollama", return_value=fake_resp):
            out_o = router.generate_suggestion("clean", dirty, schema_only=True, mode_override="ollama")
            gem_spy.assert_not_called()
            self.assertEqual(out_o["provider_used"], "ollama")

        # 4. auto falls back Gemini -> Ollama -> Deterministic honestly
        with patch.object(router, "_call_gemini", side_effect=RuntimeError("down")), patch.object(
            router, "_call_ollama", side_effect=RuntimeError("offline")
        ):
            out_f = router.generate_suggestion("clean", dirty, schema_only=True, mode_override="auto")
            self.assertEqual(out_f["provider_used"], "deterministic")
            self.assertIn("gemini_failed", out_f["fallback_reason"])
            self.assertIn("ollama_unavailable", out_f["fallback_reason"])
        settings.GEMINI_API_KEY = ""

    def test_02_suggest_readonly_edit_accept_rollback_stale_and_tenant_isolation(self):
        org_a = self._register("cop_a@test.io", "Copilot Alpha")
        org_b = self._register("cop_b@test.io", "Copilot Beta")
        h_a = {"Authorization": f"Bearer {org_a['access_token']}"}
        h_b = {"Authorization": f"Bearer {org_b['access_token']}"}

        st = self.client.get("/api/v1/harts/copilot/status", headers=h_a)
        self.assertEqual(st.status_code, 200, st.text)
        self.assertEqual(st.json()["recommended_local_model_4gb"], "qwen2.5:1.5b")

        csv_bytes = b"id,region,amount\n1, north ,100\n1, north ,100\n2,south,200\n"
        up = self.client.post(
            "/api/v1/harts/datasets/upload",
            headers=h_a,
            files={"file": ("sales.csv", io.BytesIO(csv_bytes), "text/csv")},
        )
        ds_id = up.json()["dataset"]["id"]
        orig_ver_id = up.json()["version"]["id"]

        # /suggest is strictly read-only
        sug = self.client.post(
            "/api/v1/harts/copilot/suggest",
            headers=h_a,
            json={"dataset_id": ds_id, "prompt": "Propose safe cleaning plan", "schema_only": True, "mode_override": "deterministic"},
        )
        self.assertEqual(sug.status_code, 200, sug.text)
        plan = sug.json()
        self.assertEqual(plan["status"], "proposed")
        self.assertEqual(plan["provider_used"], "deterministic")
        self.assertEqual(self.client.get(f"/api/v1/harts/datasets/{ds_id}", headers=h_a).json()["dataset"]["current_version_id"], orig_ver_id)

        # Edit & Accept recomputes plan_hash and executes deterministically
        orig_hash = plan["plan_hash"]
        acc = self.client.post(
            f"/api/v1/harts/copilot/actions/{plan['plan_id']}/accept",
            headers=h_a,
            json={"edited_payload": {"operations": ["trim_whitespace", "deduplicate"], "target_layer": "silver"}},
        )
        self.assertEqual(acc.status_code, 200, acc.text)
        acc_data = acc.json()
        self.assertEqual(acc_data["status"], "executed")
        self.assertNotEqual(acc_data["plan_hash"], orig_hash)
        self.assertEqual(acc_data["execution_result"]["after"]["duplicate_rows"], 0)
        self.assertIsNotNone(acc_data["rollback_version_id"])

        # Rollback restores previous version
        rb = self.client.post(f"/api/v1/harts/copilot/actions/{plan['plan_id']}/rollback", headers=h_a)
        self.assertEqual(rb.status_code, 200, rb.text)
        self.assertEqual(rb.json()["status"], "rolled_back")

        # Stale plan guard: propose on current version, mutate dataset, then accept -> invalidated_stale
        sug2 = self.client.post(
            "/api/v1/harts/copilot/suggest",
            headers=h_a,
            json={"dataset_id": ds_id, "prompt": "Propose safe cleaning plan", "mode_override": "deterministic"},
        ).json()
        self.client.post(f"/api/v1/harts/datasets/{ds_id}/clean", headers=h_a, json={"operations": ["trim_whitespace"], "target_layer": "silver"})
        stale = self.client.post(f"/api/v1/harts/copilot/actions/{sug2['plan_id']}/accept", headers=h_a, json={})
        self.assertEqual(stale.status_code, 200, stale.text)
        self.assertEqual(stale.json()["status"], "invalidated_stale")

        # Cross-tenant isolation
        self.assertEqual(len(self.client.get("/api/v1/harts/copilot/history", headers=h_b).json()["plans"]), 0)
        self.assertEqual(self.client.post(f"/api/v1/harts/copilot/actions/{sug2['plan_id']}/reject", headers=h_b, json={}).status_code, 404)
