"""Domain services bridging the deterministic engine, dataset, ML, and evaluator to FastAPI."""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Any


CODE_DIR = Path(__file__).resolve().parents[2]
ROOT = CODE_DIR.parent
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from agent.engine_bridge import get_engine_module, load_dataset_cached
from agent.llm_provider import resolve_provider
from agent.schemas import AgentSettingsConfig
from api.database import count_runs, get_latest_evaluation_snapshot, load_settings, save_evaluation_snapshot
from evaluation.agent_evaluation import run_batch_agent_evaluation
from ml.predictor import get_ml_metadata


@lru_cache(maxsize=1)
def get_scored_output_rows() -> list[dict[str, Any]]:
    """Load root output.csv or compute deterministically via code/main.py if absent."""
    output_path = ROOT / "output.csv"
    if output_path.exists():
        with output_path.open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    engine = get_engine_module()
    requests, data = load_dataset_cached()
    rows = []
    for req in requests:
        row, _ = engine.process(req, data)
        rows.append(row)
    return rows


def get_dashboard_summary() -> dict[str, Any]:
    requests, data = load_dataset_cached()
    rows = get_scored_output_rows()
    settings = AgentSettingsConfig(**load_settings())
    _, operating_mode, provider_health = resolve_provider(settings)

    total_budget = 0.0
    total_allocated = 0.0
    total_unallocated = 0.0
    allocated_cases = 0
    partially_allocated_cases = 0
    fully_unallocated_cases = 0

    req_by_id = {r["case_id"]: r for r in requests}
    for row in rows:
        req = req_by_id.get(row["case_id"], {})
        budget = float(req.get("budget_usd") or 0.0)
        unalloc = float(row.get("unallocated_budget_usd") or 0.0)
        allocs = json.loads(row.get("allocations_json") or "[]")
        spent = sum(float(a.get("allocation_usd") or 0.0) for a in allocs)
        total_budget += budget
        total_allocated += spent
        total_unallocated += unalloc
        if not allocs:
            fully_unallocated_cases += 1
        elif unalloc > 0:
            partially_allocated_cases += 1
            allocated_cases += 1
        else:
            allocated_cases += 1

    eval_summary = get_evaluation_summary(run_if_missing=False)
    ml_meta = get_ml_metadata()

    return {
        "total_requests": len(requests),
        "processed_requests": len(rows),
        "unique_campaigns": len({r["campaign_id"] for r in requests}),
        "allocated_cases": allocated_cases,
        "partially_allocated_cases": partially_allocated_cases,
        "fully_unallocated_cases": fully_unallocated_cases,
        "total_requested_budget_usd": round(total_budget, 2),
        "total_allocated_budget_usd": round(total_allocated, 2),
        "total_unallocated_budget_usd": round(total_unallocated, 2),
        "agent_executions_count": count_runs(),
        "operating_mode": operating_mode,
        "configured_model": settings.ollama_model if operating_mode == "local_ai" else None,
        "ollama_reachable": bool(provider_health.get("reachable")) and operating_mode == "local_ai",
        "evaluation": eval_summary.get("summary", {}),
        "ml_status": {
            "available": ml_meta.get("available", False),
            "selected_model": ml_meta.get("selected_efficiency_model"),
            "beats_baseline_mae": ml_meta.get("beats_baseline_mae"),
        },
    }


def list_campaigns_and_cases(
    *,
    search: str = "",
    objective: str = "",
    campaign_id: str = "",
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    requests, data = load_dataset_cached()
    rows = get_scored_output_rows()
    out_by_id = {r["case_id"]: r for r in rows}

    # Campaign directory summary
    campaigns_map: dict[str, dict[str, Any]] = {}
    for req in requests:
        cid = req["campaign_id"]
        if cid not in campaigns_map:
            brief = data.get("briefs_by_campaign", {}).get(cid, {})
            title = ""
            if brief.get("content"):
                first_line = brief["content"].splitlines()[0].lstrip("# ").strip()
                title = first_line
            campaigns_map[cid] = {
                "campaign_id": cid,
                "title": title or cid,
                "brief_file": brief.get("file"),
                "request_count": 0,
                "total_budget_usd": 0.0,
                "objectives": set(),
            }
        campaigns_map[cid]["request_count"] += 1
        campaigns_map[cid]["total_budget_usd"] += float(req.get("budget_usd") or 0.0)
        campaigns_map[cid]["objectives"].add(req["objective"])

    campaigns_list = [
        {
            **{k: v for k, v in item.items() if k != "objectives"},
            "total_budget_usd": round(item["total_budget_usd"], 2),
            "objectives": sorted(item["objectives"]),
        }
        for item in sorted(campaigns_map.values(), key=lambda x: x["campaign_id"])
    ]

    filtered_cases = []
    q_lower = search.strip().lower()
    for req in requests:
        if objective and req["objective"] != objective:
            continue
        if campaign_id and req["campaign_id"] != campaign_id:
            continue
        if q_lower:
            haystack = f"{req['case_id']} {req['campaign_id']} {req['question']} {req['success_event']}".lower()
            if q_lower not in haystack:
                continue
        out_row = out_by_id.get(req["case_id"], {})
        allocs = json.loads(out_row.get("allocations_json") or "[]") if out_row else []
        filtered_cases.append(
            {
                "case_id": req["case_id"],
                "campaign_id": req["campaign_id"],
                "as_of": req["as_of"],
                "budget_usd": float(req.get("budget_usd") or 0.0),
                "objective": req["objective"],
                "success_event": req["success_event"],
                "secondary_metric": req.get("secondary_metric") or None,
                "secondary_operator": req.get("secondary_operator") or None,
                "secondary_limit_pct": req.get("secondary_limit_pct") or None,
                "allocated_usd": round(sum(float(a["allocation_usd"]) for a in allocs), 2),
                "unallocated_usd": float(out_row.get("unallocated_budget_usd") or 0.0) if out_row else None,
                "question": req["question"],
            }
        )

    return {
        "campaigns": campaigns_list,
        "total_matching_cases": len(filtered_cases),
        "cases": filtered_cases[offset : offset + limit],
    }


def get_campaign_detail(campaign_id: str) -> dict[str, Any] | None:
    requests, data = load_dataset_cached()
    matching = [r for r in requests if r["campaign_id"] == campaign_id]
    if not matching:
        return None
    brief = data.get("briefs_by_campaign", {}).get(campaign_id, {})
    ads = [
        ad
        for ad in data.get("ads", {}).values()
        if ad.get("campaign_id") == campaign_id
    ]
    return {
        "campaign_id": campaign_id,
        "brief_file": brief.get("file"),
        "brief_content": brief.get("content", ""),
        "ads": ads,
        "requests": matching,
    }


def get_performance_analytics() -> dict[str, Any]:
    """Compute real historical performance metrics across campaigns, dates, and platforms."""
    engine = get_engine_module()
    requests, data = load_dataset_cached()

    by_campaign: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "campaign_id": "",
            "spend_usd": 0.0,
            "impressions": 0,
            "clicks": 0,
            "confirmed_outcomes": 0.0,
            "confirmed_revenue_usd": 0.0,
            "revenue_supported": False,
            "deliveries_count": 0,
        }
    )
    by_month: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"month": "", "spend_usd": 0.0, "confirmed_outcomes": 0.0, "clicks": 0, "impressions": 0}
    )
    by_platform: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"platform": "", "spend_usd": 0.0, "confirmed_outcomes": 0.0, "clicks": 0, "impressions": 0}
    )

    seen_deliveries: set[str] = set()
    total_spend = 0.0
    total_impressions = 0
    total_clicks = 0
    total_outcomes = 0.0
    total_revenue = 0.0
    revenue_cases_spend = 0.0

    for req in requests:
        cid = req["campaign_id"]
        cutoff = req["as_of"]
        event = req["success_event"]
        for scope in data["scopes_by_case"].get(req["case_id"], []):
            if not engine.eligible_scope(scope.get("eligible")):
                continue
            sid = scope["scope_id"]
            platform = scope.get("platform") or "Unknown"
            for d in data["deliveries_by_scope"].get(sid, []):
                did = d["delivery_id"]
                if did in seen_deliveries:
                    continue
                if not engine.date_ok(d.get("delivery_date"), cutoff):
                    continue
                ad = data["ads"].get(d.get("ad_id"))
                if not ad or ad.get("ad_source") != "campaign" or ad.get("campaign_id") != cid:
                    continue
                seen_deliveries.add(did)

                spend = float(engine.n(d.get("spend_usd")) or 0.0)
                imps = int(engine.n(d.get("impressions")) or 0)
                clicks = int(engine.n(d.get("clicks")) or 0)
                prim = engine.primary_report(did, event, cutoff, data)
                outcomes = float(prim["value"]) if prim["status"] == "confirmed" and prim["value"] is not None else 0.0

                total_spend += spend
                total_impressions += imps
                total_clicks += clicks
                total_outcomes += outcomes

                camp = by_campaign[cid]
                camp["campaign_id"] = cid
                camp["spend_usd"] += spend
                camp["impressions"] += imps
                camp["clicks"] += clicks
                camp["confirmed_outcomes"] += outcomes
                camp["deliveries_count"] += 1

                # Only calculate revenue / ROAS when explicit outcome_value_usd or signed contribution exists
                unit_contrib = engine.contribution(req, ad["ad_id"])
                if unit_contrib is not None and prim["status"] == "confirmed" and outcomes > 0:
                    rev = outcomes * unit_contrib
                    camp["confirmed_revenue_usd"] += rev
                    camp["revenue_supported"] = True
                    total_revenue += rev
                    revenue_cases_spend += spend

                month = str(d.get("delivery_date") or "")[:7] or "unknown"
                m_row = by_month[month]
                m_row["month"] = month
                m_row["spend_usd"] += spend
                m_row["confirmed_outcomes"] += outcomes
                m_row["clicks"] += clicks
                m_row["impressions"] += imps

                p_row = by_platform[platform]
                p_row["platform"] = platform
                p_row["spend_usd"] += spend
                p_row["confirmed_outcomes"] += outcomes
                p_row["clicks"] += clicks
                p_row["impressions"] += imps

    campaign_rows = []
    for item in sorted(by_campaign.values(), key=lambda x: x["campaign_id"]):
        cpa = item["spend_usd"] / item["confirmed_outcomes"] if item["confirmed_outcomes"] > 0 else None
        roas = (
            item["confirmed_revenue_usd"] / item["spend_usd"]
            if item["revenue_supported"] and item["spend_usd"] > 0
            else None
        )
        ctr = (100.0 * item["clicks"] / item["impressions"]) if item["impressions"] > 0 else None
        campaign_rows.append(
            {
                "campaign_id": item["campaign_id"],
                "deliveries_count": item["deliveries_count"],
                "spend_usd": round(item["spend_usd"], 2),
                "impressions": item["impressions"],
                "clicks": item["clicks"],
                "ctr_pct": round(ctr, 2) if ctr is not None else None,
                "confirmed_outcomes": round(item["confirmed_outcomes"], 2),
                "cpa_usd": round(cpa, 2) if cpa is not None else None,
                "confirmed_revenue_usd": round(item["confirmed_revenue_usd"], 2) if item["revenue_supported"] else None,
                "roas": round(roas, 2) if roas is not None else None,
            }
        )

    monthly_rows = [
        {
            "month": m["month"],
            "spend_usd": round(m["spend_usd"], 2),
            "confirmed_outcomes": round(m["confirmed_outcomes"], 2),
            "cpa_usd": round(m["spend_usd"] / m["confirmed_outcomes"], 2) if m["confirmed_outcomes"] > 0 else None,
            "clicks": m["clicks"],
            "impressions": m["impressions"],
        }
        for m in sorted(by_month.values(), key=lambda x: x["month"])
    ]

    platform_rows = [
        {
            "platform": p["platform"],
            "spend_usd": round(p["spend_usd"], 2),
            "confirmed_outcomes": round(p["confirmed_outcomes"], 2),
            "cpa_usd": round(p["spend_usd"] / p["confirmed_outcomes"], 2) if p["confirmed_outcomes"] > 0 else None,
            "ctr_pct": round(100.0 * p["clicks"] / p["impressions"], 2) if p["impressions"] > 0 else None,
        }
        for p in sorted(by_platform.values(), key=lambda x: x["spend_usd"], reverse=True)
    ]

    return {
        "totals": {
            "unique_deliveries": len(seen_deliveries),
            "total_spend_usd": round(total_spend, 2),
            "total_impressions": total_impressions,
            "total_clicks": total_clicks,
            "total_confirmed_outcomes": round(total_outcomes, 2),
            "overall_cpa_usd": round(total_spend / total_outcomes, 2) if total_outcomes > 0 else None,
            "overall_roas_supported_only": round(total_revenue / revenue_cases_spend, 2) if revenue_cases_spend > 0 else None,
            "roas_note": "ROAS is computed strictly on deliveries with explicit signed contribution or outcome_value_usd; campaigns without financial value terms report null ROAS.",
        },
        "by_campaign": campaign_rows,
        "by_month": monthly_rows,
        "by_platform": platform_rows,
    }


def get_experiments_overview() -> dict[str, Any]:
    """Summarize completed, pending, failed-constraint, and proposed A/B experiments."""
    engine = get_engine_module()
    requests, data = load_dataset_cached()
    rows = get_scored_output_rows()
    req_by_id = {r["case_id"]: r for r in requests}

    analyzed_map: dict[str, dict[str, Any]] = {}
    proposed_list: list[dict[str, Any]] = []

    for row in rows:
        case_id = row["case_id"]
        req = req_by_id.get(case_id, {})
        comps = json.loads(row.get("comparisons_json") or "[]")
        for comp in comps:
            if comp.get("status") == "analyzed":
                cid = comp.get("comparison_id")
                if not cid or cid in analyzed_map:
                    continue
                finding = comp.get("finding") or ""
                lower_finding = finding.lower()
                if "pending/unavailable" in lower_finding:
                    exp_state = "pending"
                elif "fails" in lower_finding and "passes" not in lower_finding:
                    exp_state = "failed_constraint"
                elif "fails" in lower_finding and "passes" in lower_finding:
                    exp_state = "mixed_arm_constraint_fail"
                else:
                    exp_state = "completed"
                analyzed_map[cid] = {
                    "comparison_id": cid,
                    "sample_case_id": case_id,
                    "campaign_id": req.get("campaign_id"),
                    "experiment_status": exp_state,
                    "arms": comp.get("arms", []),
                    "varied": comp.get("varied", []),
                    "held_fixed": comp.get("held_fixed", []),
                    "finding": finding,
                }
            elif comp.get("status") == "proposed":
                proposed_list.append(
                    {
                        "case_id": case_id,
                        "campaign_id": req.get("campaign_id"),
                        "arms": comp.get("arms", []),
                        "varied": comp.get("varied", []),
                        "held_fixed": comp.get("held_fixed", []),
                        "decision_rule": comp.get("decision_rule"),
                        "estimated_cost_usd": comp.get("estimated_cost_usd"),
                        "available_for_test_usd": comp.get("available_for_test_usd"),
                        "fits_budget": comp.get("fits_budget"),
                        "budget_headroom_usd": comp.get("budget_headroom_usd"),
                        "shortfall_usd": comp.get("shortfall_usd"),
                    }
                )

    analyzed_items = sorted(analyzed_map.values(), key=lambda x: x["comparison_id"])
    status_counts = defaultdict(int)
    for item in analyzed_items:
        status_counts[item["experiment_status"]] += 1

    return {
        "analyzed_count": len(analyzed_items),
        "proposed_count": len(proposed_list),
        "status_counts": dict(status_counts),
        "analyzed_experiments": analyzed_items,
        "proposed_experiments": proposed_list,
    }


def get_evaluation_summary(run_if_missing: bool = True) -> dict[str, Any]:
    """Return independent evaluator summary, reference match counts, agent checks, and ML validation."""
    cached = get_latest_evaluation_snapshot()
    if cached and not run_if_missing:
        return cached

    eval_md_path = CODE_DIR / "evaluation" / "evaluation.md"
    verdicts: list[dict[str, str]] = []
    summary_data: dict[str, Any] = {
        "total_cases": 500,
        "passed": 0,
        "failed": 0,
        "reference_match": "0/37",
        "priced_test_match": "0/2",
        "fully_unallocated": 0,
        "partially_unallocated": 0,
        "fully_allocated": 0,
    }

    if eval_md_path.exists():
        text = eval_md_path.read_text(encoding="utf-8", errors="replace")
        for line in text.splitlines():
            if line.startswith("- Requests in source:"):
                summary_data["total_cases"] = int(line.split("**")[1])
            elif line.startswith("- Cases passing automated integrity"):
                summary_data["passed"] = int(line.split("**")[1])
            elif line.startswith("- Cases with one or more automated failures:"):
                summary_data["failed"] = int(line.split("**")[1])
            elif line.startswith("- Fully unallocated cases:"):
                summary_data["fully_unallocated"] = int(line.split("**")[1])
            elif line.startswith("- Partially unallocated cases:"):
                summary_data["partially_unallocated"] = int(line.split("**")[1])
            elif line.startswith("- Fully allocated cases:"):
                summary_data["fully_allocated"] = int(line.split("**")[1])
            elif line.startswith("- Exact allocation and unallocated-budget matches:"):
                summary_data["reference_match"] = line.split("**")[1].replace(" ", "")
            elif line.startswith("- Priced A/B feasibility matches"):
                summary_data["priced_test_match"] = line.split("**")[1].replace(" ", "")
            elif line.startswith("| case_"):
                parts = [p.strip() for p in line.strip("|").split("|")]
                if len(parts) >= 3:
                    verdicts.append(
                        {"case_id": parts[0], "verdict": parts[1], "findings": parts[2]}
                    )

    if cached:
        return {
            "summary": summary_data,
            "agent_evaluation": cached.get("agent_evaluation", {}),
            "ml_validation": get_ml_metadata(),
            "verdicts": verdicts,
        }

    if not run_if_missing:
        return {
            "summary": summary_data,
            "agent_evaluation": {},
            "ml_validation": get_ml_metadata(),
            "verdicts": verdicts,
        }

    agent_eval = run_batch_agent_evaluation(sample_limit=15)
    snapshot = {
        "summary": summary_data,
        "agent_evaluation": agent_eval,
        "ml_validation": get_ml_metadata(),
    }
    save_evaluation_snapshot(snapshot)
    return {**snapshot, "verdicts": verdicts}

