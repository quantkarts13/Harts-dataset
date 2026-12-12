"""Comprehensive B2B SaaS backend tests: Auth, RBAC, Tenant Isolation, AI Assistant, Approvals, Reports, Billing."""

from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image


BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


class SaaSPlatformTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        db_url = f"sqlite:///{(Path(cls.tmp.name) / 'test_saas.sqlite').as_posix()}"
        os.environ["DATABASE_URL"] = db_url
        os.environ["UPLOAD_DIR"] = str(Path(cls.tmp.name) / "uploads")
        os.environ["HOSTED_MODE"] = "true"

        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from app.core.config import settings
        from app.db import session as db_session
        from app.db.session import Base
        from app.main import app

        settings.DATABASE_URL = db_url
        db_session.engine.dispose()
        db_session.engine = create_engine(db_url, connect_args={"check_same_thread": False}, pool_pre_ping=True)
        db_session.SessionLocal = sessionmaker(bind=db_session.engine, autoflush=False, autocommit=False, expire_on_commit=False)

        Base.metadata.create_all(bind=db_session.engine)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        from app.db.session import engine
        engine.dispose()
        cls.tmp.cleanup()

    def _register(self, email: str, org_name: str, seed_demo: bool = True) -> dict:
        r = self.client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "full_name": "Test Owner",
                "password": "StrongPassword123!",
                "organization_name": org_name,
                "seed_demo_campaigns": seed_demo,
            },
        )
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def test_01_auth_lifecycle_and_refresh_rotation(self):
        reg = self._register("alice@acme.test", "Acme Marketing")
        token = reg["access_token"]
        refresh = reg["refresh_token"]
        verify_tok = reg["dev_verification_token"]

        # Verify email
        rv = self.client.post("/api/v1/auth/verify-email", json={"token": verify_tok})
        self.assertEqual(rv.status_code, 200)

        # Me endpoint
        me = self.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(me.status_code, 200)
        self.assertTrue(me.json()["user"]["is_verified"])
        self.assertEqual(me.json()["organization"]["role"], "owner")

        # Refresh token rotation
        ref_res = self.client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
        self.assertEqual(ref_res.status_code, 200)
        new_refresh = ref_res.json()["refresh_token"]
        self.assertNotEqual(new_refresh, refresh)

        # Reusing old refresh token must fail
        reused = self.client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
        self.assertEqual(reused.status_code, 401)

        # Forgot + reset password
        fp = self.client.post("/api/v1/auth/forgot-password", json={"email": "alice@acme.test"})
        self.assertEqual(fp.status_code, 200)
        reset_tok = fp.json()["dev_reset_token"]
        rp = self.client.post(
            "/api/v1/auth/reset-password",
            json={"token": reset_tok, "new_password": "NewStrongPassword456!"},
        )
        self.assertEqual(rp.status_code, 200)

        # Login with new password
        lg = self.client.post(
            "/api/v1/auth/login",
            json={"email": "alice@acme.test", "password": "NewStrongPassword456!"},
        )
        self.assertEqual(lg.status_code, 200)

    def test_02_tenant_isolation_and_rbac_enforcement(self):
        org_a = self._register("owner_a@orga.test", "Org A")
        org_b = self._register("owner_b@orgb.test", "Org B")
        h_a = {"Authorization": f"Bearer {org_a['access_token']}"}
        h_b = {"Authorization": f"Bearer {org_b['access_token']}"}

        # Org A creates a campaign
        c_res = self.client.post(
            "/api/v1/campaigns",
            headers=h_a,
            json={"name": "Secret Org A Campaign", "budget_usd": 400.0},
        )
        self.assertEqual(c_res.status_code, 201)
        camp_a_id = c_res.json()["id"]

        # Org B cannot access Org A's campaign or spoof X-Organization-Id
        self.assertEqual(self.client.get(f"/api/v1/campaigns/{camp_a_id}", headers=h_b).status_code, 404)
        spoof = self.client.get(
            "/api/v1/campaigns",
            headers={**h_b, "X-Organization-Id": org_a["organization"]["id"]},
        )
        self.assertEqual(spoof.status_code, 403)

        # Invite a viewer to Org A
        inv = self.client.post(
            "/api/v1/organizations/team/invite",
            headers=h_a,
            json={"email": "viewer@orga.test", "role": "viewer"},
        )
        self.assertEqual(inv.status_code, 201)
        inv_tok = inv.json()["dev_invite_token"]

        viewer_reg = self._register("viewer@orga.test", "Viewer Personal Org", seed_demo=False)
        h_viewer = {"Authorization": f"Bearer {viewer_reg['access_token']}"}
        acc = self.client.post("/api/v1/organizations/team/accept-invite", headers=h_viewer, json={"token": inv_tok})
        self.assertEqual(acc.status_code, 200)

        # Viewer acting in Org A can read campaigns but CANNOT create campaigns
        h_viewer_in_a = {**h_viewer, "X-Organization-Id": org_a["organization"]["id"]}
        self.assertEqual(self.client.get("/api/v1/campaigns", headers=h_viewer_in_a).status_code, 200)
        denied = self.client.post(
            "/api/v1/campaigns",
            headers=h_viewer_in_a,
            json={"name": "Viewer Unauthorized", "budget_usd": 100},
        )
        self.assertEqual(denied.status_code, 403)

    def test_03_assistant_clarification_execution_approval_and_reports(self):
        reg = self._register("ops@karts.test", "Karts Ops")
        headers = {"Authorization": f"Bearer {reg['access_token']}"}

        # 1. Ambiguous request triggers clarification instead of blind execution (seeded org has 2 campaigns)
        chat_ambig = self.client.post(
            "/api/v1/agent/assistant/chat",
            headers=headers,
            json={"message": "Optimize my advertising budget."},
        )
        self.assertEqual(chat_ambig.status_code, 200)
        self.assertEqual(chat_ambig.json()["status"], "awaiting_clarification")
        self.assertGreater(len(chat_ambig.json()["clarification_questions"]), 0)
        conv_id = chat_ambig.json()["conversation_id"]

        # 2. Pick seeded Starbucks campaign and clarify -> executes deterministic engine & creates ApprovalRequest
        camps = self.client.get("/api/v1/campaigns", headers=headers).json()["campaigns"]
        starbucks = next(c for c in camps if c["source_campaign_id"] == "campaign_03")

        chat_exec = self.client.post(
            "/api/v1/agent/assistant/chat",
            headers=headers,
            json={
                "conversation_id": conv_id,
                "campaign_id": starbucks["id"],
                "message": "Optimize the $580 budget for Starbucks.",
            },
        )
        self.assertEqual(chat_exec.status_code, 200, chat_exec.text)
        task = chat_exec.json()["task"]
        self.assertIsNotNone(task)
        self.assertEqual(task["status"], "awaiting_approval")
        self.assertGreater(len(task["tools_selected"]), 3)

        # 3. SSE stream returns real recorded execution logs
        sse = self.client.get(f"/api/v1/agent/tasks/{task['id']}/stream", headers=headers)
        self.assertEqual(sse.status_code, 200)
        self.assertIn("data:", sse.text)

        # 4. Approve proposed allocation -> updates campaign.allocated_budget_usd
        approvals = self.client.get("/api/v1/agent/approvals?status=pending", headers=headers).json()["approvals"]
        self.assertGreaterEqual(len(approvals), 1)
        app_id = approvals[0]["id"]
        dec = self.client.post(
            f"/api/v1/agent/approvals/{app_id}/decision",
            headers=headers,
            json={"decision": "approved", "review_note": "Approved for Q4 rollout"},
        )
        self.assertEqual(dec.status_code, 200)

        updated_camp = self.client.get(f"/api/v1/campaigns/{starbucks['id']}", headers=headers).json()["campaign"]
        self.assertGreater(updated_camp["allocated_budget_usd"], 0.0)

        # 5. Creative upload + Pillow tone analysis
        img_buf = io.BytesIO()
        Image.new("RGB", (120, 80), color=(20, 20, 30)).save(img_buf, format="PNG")
        img_buf.seek(0)
        up = self.client.post(
            "/api/v1/creatives/upload",
            headers=headers,
            data={"campaign_id": starbucks["id"]},
            files={"file": ("hero_dark.png", img_buf, "image/png")},
        )
        self.assertEqual(up.status_code, 201, up.text)
        self.assertEqual(up.json()["dominant_tone"], "dark")
        self.assertEqual(up.json()["width"], 120)

        # 6. CSV Evidence upload
        csv_bytes = io.BytesIO(b"ad_name,spend_usd,conversions\nad_12,100,12\nad_13,150,20\n")
        csv_up = self.client.post(
            "/api/v1/evidence/upload-csv",
            headers=headers,
            data={"campaign_id": starbucks["id"]},
            files={"file": ("perf.csv", csv_bytes, "text/csv")},
        )
        self.assertEqual(csv_up.status_code, 201)
        self.assertEqual(csv_up.json()["row_count"], 2)

        # 7. Analytics & CSV/PDF Report exports
        dash = self.client.get("/api/v1/analytics/dashboard", headers=headers)
        self.assertEqual(dash.status_code, 200)
        self.assertGreaterEqual(dash.json()["kpis"]["total_campaigns"], 2)

        csv_rep = self.client.get("/api/v1/reports/export.csv", headers=headers)
        self.assertEqual(csv_rep.status_code, 200)
        self.assertIn("campaign_id,name,status", csv_rep.text)

        pdf_rep = self.client.get("/api/v1/reports/export.pdf", headers=headers)
        self.assertEqual(pdf_rep.status_code, 200)
        self.assertTrue(pdf_rep.content.startswith(b"%PDF"))

        # 8. Billing upgrade in development mode
        sub_up = self.client.post("/api/v1/billing/subscribe", headers=headers, json={"plan": "growth"})
        self.assertEqual(sub_up.status_code, 200)
        self.assertEqual(sub_up.json()["plan"], "growth")
        self.assertEqual(sub_up.json()["billing_mode"], "development")

    def test_04_redis_cache_postgis_geo_and_legacy_api_compatibility(self):
        reg = self._register("geo@karts.test", "Geo Org")
        headers = {"Authorization": f"Bearer {reg['access_token']}"}

        # 1. SaaS health includes Redis & PostGIS status
        h1 = self.client.get("/api/v1/health")
        self.assertEqual(h1.status_code, 200)
        self.assertIn("cache", h1.json())
        self.assertIn("postgis_enabled", h1.json())

        # 2. Geo / PostGIS nearby-scopes & overlap-check on seeded Boston/Seattle scopes
        nearby = self.client.get(
            "/api/v1/geo/nearby-scopes?latitude=42.3601&longitude=-71.0589&max_distance_km=50",
            headers=headers,
        )
        self.assertEqual(nearby.status_code, 200)
        self.assertGreaterEqual(len(nearby.json()["matches"]), 1)

        overlap = self.client.post(
            "/api/v1/geo/overlap-check",
            headers=headers,
            json={"latitude": 42.37, "longitude": -71.06, "radius_km": 25},
        )
        self.assertEqual(overlap.status_code, 200)
        self.assertGreaterEqual(overlap.json()["overlap_count"], 1)

        # 3. Legacy /api/* compatibility endpoints no longer 404
        for ep in ["/api/health", "/api/dashboard", "/api/performance", "/api/agent/runs?limit=6", "/api/tools"]:
            res = self.client.get(ep)
            self.assertEqual(res.status_code, 200, f"{ep} returned {res.status_code}")


if __name__ == "__main__":
    unittest.main()
