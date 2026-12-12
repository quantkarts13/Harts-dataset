"""Comprehensive tests for the Autonomous Campaign AI Agent, API, DB, ML, and Evaluator."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pydantic import BaseModel


ROOT = Path(__file__).resolve().parents[2]
CODE_DIR = ROOT / "code"
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from agent.engine_bridge import load_dataset_cached
from agent.llm_provider import OllamaProvider, resolve_provider
from agent.orchestrator import CampaignAgentOrchestrator, build_default_registry
from agent.schemas import AgentSettingsConfig, CampaignAgentRequest
from agent.tool_registry import RegisteredTool, ToolRegistry
from api import database as app_db
from api.main import app
from evaluation.agent_evaluation import evaluate_agent_decision
from ml.evaluation.evaluate_models import evaluate_ml_pipeline


class DummyInput(BaseModel):
    value: int


class DummyOutput(BaseModel):
    summary: str
    evidence_ids: list[str] = []


class ToolRegistryAndSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.requests, cls.data = load_dataset_cached()
        cls.req_by_id = {r["case_id"]: r for r in cls.requests}

    def test_01_dynamic_tool_selection_skips_unneeded_tools(self):
        orch = CampaignAgentOrchestrator(
            settings=AgentSettingsConfig(operating_mode="free_hosted"),
            requests=self.requests,
            data=self.data,
        )
        # Custom request without secondary_metric skips analyze_secondary_metrics
        res_no_sec = orch.run(
            CampaignAgentRequest(
                campaign_id="campaign_03",
                budget_usd=120.0,
                objective="cost_per_outcome",
                success_event="fulfilled_first_in_app_order",
                secondary_metric=None,
                question="Where should we invest budget?",
                mode_override="free_hosted",
            )
        )
        called_no_sec = [s.selected_tool for s in res_no_sec.steps]
        self.assertNotIn("analyze_secondary_metrics", called_no_sec)
        self.assertIn("get_historical_performance", called_no_sec)

        # case_46 skips get_ab_experiments and propose_ab_experiment
        res_46 = orch.run(CampaignAgentRequest(case_id="case_46", mode_override="free_hosted"))
        self.assertNotIn("get_ab_experiments", [s.selected_tool for s in res_46.steps])

        # Case with A/B test evidence dynamically calls get_ab_experiments
        res_ab = orch.run(CampaignAgentRequest(case_id="case_41", mode_override="free_hosted"))
        self.assertIn("get_ab_experiments", [s.selected_tool for s in res_ab.steps])

    def test_02_tool_registry_definitions_and_duplicate_registration(self):
        reg = build_default_registry()
        self.assertEqual(len(reg.tool_names()), 8)
        with self.assertRaises(ValueError):
            reg.register(reg.get("get_campaign_brief"))

    def test_03_invalid_tool_arguments_rejected(self):
        reg = ToolRegistry()
        reg.register(
            RegisteredTool(
                name="dummy",
                description="dummy",
                evidence_sources=["test"],
                input_model=DummyInput,
                output_model=DummyOutput,
                handler=lambda a, r, s, d: {"summary": f"ok {a.value}", "evidence_ids": []},
            )
        )
        orch = CampaignAgentOrchestrator(requests=self.requests, data=self.data)
        state = orch.requests_by_id["case_36"]
        from agent.evidence_manager import EvidenceManager
        em = EvidenceManager(self.data)
        ev_state = em.create_state(state)
        rec = reg.execute(
            iteration=1,
            tool_name="dummy",
            raw_arguments={"value": "not-an-int"},
            request=state,
            state=ev_state,
            data=self.data,
            seen_signatures=set(),
        )
        self.assertEqual(rec.status, "error")
        self.assertIsNotNone(rec.error)

    def test_04_duplicate_call_prevention(self):
        reg = build_default_registry()
        from agent.evidence_manager import EvidenceManager
        req = self.req_by_id["case_36"]
        state = EvidenceManager(self.data).create_state(req)
        seen = set()
        first = reg.execute(
            iteration=1,
            tool_name="get_campaign_brief",
            raw_arguments={"campaign_id": req["campaign_id"]},
            request=req,
            state=state,
            data=self.data,
            seen_signatures=seen,
        )
        second = reg.execute(
            iteration=2,
            tool_name="get_campaign_brief",
            raw_arguments={"campaign_id": req["campaign_id"]},
            request=req,
            state=state,
            data=self.data,
            seen_signatures=seen,
        )
        self.assertEqual(first.status, "success")
        self.assertEqual(second.status, "skipped_duplicate")

    def test_05_max_iteration_enforcement_and_termination(self):
        orch_iter = CampaignAgentOrchestrator(
            settings=AgentSettingsConfig(operating_mode="free_hosted", max_iterations=2, max_tool_calls=5),
            requests=self.requests,
            data=self.data,
        )
        res_iter = orch_iter.run(CampaignAgentRequest(case_id="case_36", mode_override="free_hosted"))
        self.assertEqual(res_iter.iterations, 2)
        self.assertIn("max_iterations_reached", res_iter.termination_reason)

        orch_calls = CampaignAgentOrchestrator(
            settings=AgentSettingsConfig(operating_mode="free_hosted", max_iterations=8, max_tool_calls=2),
            requests=self.requests,
            data=self.data,
        )
        res_calls = orch_calls.run(CampaignAgentRequest(case_id="case_36", mode_override="free_hosted"))
        self.assertEqual(res_calls.tool_calls_count, 2)
        self.assertIn("max_tool_calls_reached", res_calls.termination_reason)

    def test_06_ollama_unavailable_falls_back_honestly(self):
        settings = AgentSettingsConfig(
            operating_mode="local_ai",
            ollama_base_url="http://127.0.0.1:59999",
            ollama_model="qwen2.5:3b",
            request_timeout_seconds=5,
        )
        provider, mode, health = resolve_provider(settings)
        self.assertEqual(mode, "local_deterministic_fallback")
        self.assertFalse(health["reachable"])
        self.assertEqual(provider.provider_name, "deterministic_fallback")

    def test_07_ollama_mock_native_and_json_adapter_and_recovery(self):
        provider = OllamaProvider(base_url="http://localhost:11434", model="qwen2.5:3b")
        # Mock native tool call
        with patch.object(
            provider,
            "_http_json",
            return_value={
                "message": {
                    "content": "",
                    "tool_calls": [
                        {"function": {"name": "get_campaign_brief", "arguments": {"campaign_id": "campaign_02"}}}
                    ],
                },
                "prompt_eval_count": 40,
                "eval_count": 12,
            },
        ):
            choice = provider.select_next_tool(
                request_summary={"case_id": "case_36"},
                gaps=["missing_campaign_brief"],
                tools=build_default_registry().list_definitions(),
                completed_tools=[],
                evidence_snapshot={},
            )
            self.assertEqual(choice["tool_name"], "get_campaign_brief")
            self.assertEqual(choice["adapter_used"], "native_tool_call")

        # Mock JSON adapter fallback when model outputs fenced JSON
        with patch.object(
            provider,
            "_http_json",
            return_value={
                "message": {
                    "content": '```json\n{"tool_name": "validate_scope_and_budget", "arguments": {}, "reason": "Need scope limits"}\n```',
                },
                "prompt_eval_count": 50,
                "eval_count": 20,
            },
        ):
            choice2 = provider.select_next_tool(
                request_summary={"case_id": "case_36"},
                gaps=["missing_scope_and_budget"],
                tools=build_default_registry().list_definitions(),
                completed_tools=["get_campaign_brief"],
                evidence_snapshot={},
            )
            self.assertEqual(choice2["tool_name"], "validate_scope_and_budget")
            self.assertEqual(choice2["adapter_used"], "json_adapter")

        # Full orchestrator run with mocked Ollama + recovery when LLM returns an unknown tool
        orch = CampaignAgentOrchestrator(
            settings=AgentSettingsConfig(operating_mode="local_ai", ollama_model="qwen2.5:3b"),
            requests=self.requests,
            data=self.data,
        )
        mock_responses = iter([
            {"models": [{"name": "qwen2.5:3b"}]},  # /api/tags
            {"message": {"content": '{"tool_name": "nonexistent_tool", "arguments": {}, "reason": "bad"}'}},
            {"message": {"content": '{"tool_name": "validate_scope_and_budget", "arguments": {}, "reason": "check scopes"}'}},
        ])
        def fake_http(path, payload=None, timeout=None):
            if path == "/api/tags":
                return {"models": [{"name": "qwen2.5:3b"}]}
            try:
                return next(mock_responses)
            except StopIteration:
                return {"message": {"content": '{"concise_summary": "Grounded summary.", "recommended_next_action": "Monitor."}'}}

        with patch("agent.llm_provider.OllamaProvider._http_json", side_effect=fake_http):
            res = orch.run(CampaignAgentRequest(case_id="case_36", mode_override="local_ai"))
            self.assertEqual(res.operating_mode, "local_ai")
            self.assertEqual(res.model_used, "qwen2.5:3b")
            self.assertGreater(res.llm_calls, 0)
            self.assertTrue(res.evaluation["passed"])

    def test_08_missing_economics_and_cutoff_and_pending_safety(self):
        orch = CampaignAgentOrchestrator(
            settings=AgentSettingsConfig(operating_mode="free_hosted"),
            requests=self.requests,
            data=self.data,
        )
        # case_59 lacks signed contribution values
        res = orch.run(CampaignAgentRequest(case_id="case_59", mode_override="free_hosted"))
        self.assertEqual(res.allocations, [])
        self.assertTrue(any("signed" in msg.lower() for msg in res.missing_information))
        self.assertTrue(res.evaluation["passed"])

        # Early as_of cutoff excludes future deliveries
        early_res = orch.run(
            CampaignAgentRequest(
                campaign_id="campaign_03",
                as_of="2020-01-01",
                budget_usd=100.0,
                objective="cost_per_outcome",
                success_event="fulfilled_first_in_app_order",
                mode_override="free_hosted",
            )
        )
        self.assertEqual(early_res.allocations, [])
        self.assertEqual(early_res.unallocated_budget_usd, 100.0)

    def test_09_independent_evaluator_rejects_fabricated_evidence_and_mode_dishonesty(self):
        orch = CampaignAgentOrchestrator(
            settings=AgentSettingsConfig(operating_mode="free_hosted"),
            requests=self.requests,
            data=self.data,
        )
        res = orch.run(CampaignAgentRequest(case_id="case_36", mode_override="free_hosted")).model_dump()
        tampered = json.loads(json.dumps(res))
        tampered["evidence_refs"].append({"source_id": "FAKE_ID_999", "detail": "fabricated"})
        tampered["operating_mode"] = "free_hosted_deterministic"
        tampered["model_used"] = "fake-gpt"
        ev = evaluate_agent_decision(
            result=tampered,
            request=self.req_by_id["case_36"],
            data=self.data,
            is_scored_case=True,
        )
        self.assertFalse(ev["passed"])
        self.assertFalse(ev["checks"]["B_evidence_retrieval"])
        self.assertFalse(ev["checks"]["I_mode_honesty"])

    def test_10_ml_pipeline_validation(self):
        ml_eval = evaluate_ml_pipeline()
        self.assertTrue(ml_eval["passed"])
        self.assertLess(ml_eval["temporal_test_mae"], ml_eval["baseline_median_mae"])


class BackendAPIAndPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_state.sqlite"
        os.environ["APP_DB_PATH"] = str(self.db_path)
        os.environ["HOSTED_MODE"] = "true"
        app_db.init_db(self.db_path)

    def tearDown(self):
        os.environ.pop("APP_DB_PATH", None)
        os.environ.pop("HOSTED_MODE", None)
        self.tmp_dir.cleanup()

    async def _asgi_call(self, method: str, path: str, body: dict | None = None):
        raw_body = json.dumps(body).encode("utf-8") if body is not None else b""
        query_str = ""
        if "?" in path:
            path, query_str = path.split("?", 1)
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "query_string": query_str.encode(),
            "headers": [(b"content-type", b"application/json")] if body is not None else [],
            "client": ("127.0.0.1", 50000),
            "server": ("127.0.0.1", 8000),
        }
        sent = False

        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": raw_body, "more_body": False}
            return {"type": "http.disconnect"}

        messages = []

        async def send(msg):
            messages.append(msg)

        await app(scope, receive, send)
        status = next(m["status"] for m in messages if m["type"] == "http.response.start")
        resp_body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
        return status, json.loads(resp_body.decode("utf-8"))

    def test_11_api_endpoints_sqlite_persistence_and_trace_completeness(self):
        async def run_flow():
            for ep in [
                "/api/health",
                "/api/dashboard",
                "/api/campaigns?limit=5",
                "/api/campaigns/campaign_03",
                "/api/performance",
                "/api/experiments",
                "/api/evaluation?sample_limit=3&verdict_limit=10",
                "/api/models",
                "/api/settings",
                "/api/tools",
            ]:
                st, payload = await self._asgi_call("GET", ep)
                self.assertEqual(st, 200, f"{ep} returned {st}: {payload}")

            # Persist settings update
            st, updated = await self._asgi_call(
                "POST",
                "/api/settings",
                {"ollama_model": "llama3.2:3b", "max_tool_calls": 9},
            )
            self.assertEqual(st, 200)
            self.assertEqual(updated["ollama_model"], "llama3.2:3b")

            # Run agent via API & verify persistence + trace
            st, run_res = await self._asgi_call(
                "POST",
                "/api/agent/run",
                {"case_id": "case_36", "mode_override": "free_hosted"},
            )
            self.assertEqual(st, 200)
            self.assertTrue(run_res["evaluation"]["passed"])
            run_id = run_res["run_id"]

            st, fetched = await self._asgi_call("GET", f"/api/agent/runs/{run_id}")
            self.assertEqual(st, 200)
            self.assertEqual(fetched["status"], "completed")

            st, trace = await self._asgi_call("GET", f"/api/agent/runs/{run_id}/trace")
            self.assertEqual(st, 200)
            self.assertGreaterEqual(len(trace["steps"]), 5)
            for step in trace["steps"]:
                self.assertIn("tool_name", step)
                self.assertIn("duration_ms", step)
                self.assertIn("arguments", step)

        asyncio.run(run_flow())
        # Verify persisted in SQLite across fresh read
        persisted = app_db.list_runs(limit=10, db_path=self.db_path)
        self.assertEqual(len(persisted), 1)
        self.assertEqual(app_db.load_settings(self.db_path)["ollama_model"], "llama3.2:3b")

    def test_12_frontend_dist_build_exists(self):
        dist_index = ROOT / "frontend" / "dist" / "index.html"
        self.assertTrue(dist_index.exists(), "Run npm --prefix frontend run build before integration check.")


if __name__ == "__main__":
    unittest.main()
