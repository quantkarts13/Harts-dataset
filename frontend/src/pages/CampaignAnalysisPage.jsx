import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { StatusBadge } from '../components/StatusBadge';
import { api } from '../services/api';

export function CampaignAnalysisPage() {
  const [mode, setMode] = useState('scored'); // scored | custom
  const [campaignsData, setCampaignsData] = useState({ campaigns: [], cases: [] });
  const [search, setSearch] = useState('');
  const [selectedCaseId, setSelectedCaseId] = useState('case_36');
  const [customForm, setCustomForm] = useState({
    campaign_id: 'campaign_03',
    budget_usd: 150,
    objective: 'cost_per_outcome',
    as_of: '2026-12-31',
    success_event: '',
    secondary_metric: '',
    secondary_operator: '<=',
    secondary_limit_pct: '',
    question: 'Which ad placement should receive the remaining budget and what should we test next?',
  });
  const [backgroundMode, setBackgroundMode] = useState(false);
  const [running, setRunning] = useState(false);
  const [pollingRunId, setPollingRunId] = useState(null);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    api.campaigns({ limit: 500 }).then((res) => {
      setCampaignsData(res);
      if (res.cases?.length && !res.cases.some((c) => c.case_id === selectedCaseId)) {
        setSelectedCaseId(res.cases[0].case_id);
      }
    }).catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    if (!pollingRunId) return;
    const timer = setInterval(async () => {
      try {
        const run = await api.agentRun(pollingRunId);
        if (run.status === 'completed' && run.result) {
          setResult(run.result);
          setPollingRunId(null);
          setRunning(false);
        } else if (run.status === 'failed') {
          setError(run.error || 'Agent execution failed.');
          setPollingRunId(null);
          setRunning(false);
        }
      } catch (err) {
        setError(err.message);
        setPollingRunId(null);
        setRunning(false);
      }
    }, 1000);
    return () => clearInterval(timer);
  }, [pollingRunId]);

  const filteredCases = campaignsData.cases.filter((c) => {
    if (!search.trim()) return true;
    const q = search.toLowerCase();
    return (
      c.case_id.toLowerCase().includes(q) ||
      c.campaign_id.toLowerCase().includes(q) ||
      c.question.toLowerCase().includes(q)
    );
  });

  const activeCase = campaignsData.cases.find((c) => c.case_id === selectedCaseId);

  async function handleRun(e) {
    e.preventDefault();
    setRunning(true);
    setError('');
    setResult(null);

    try {
      const payload =
        mode === 'scored'
          ? { case_id: selectedCaseId, background: backgroundMode }
          : {
              campaign_id: customForm.campaign_id,
              budget_usd: Number(customForm.budget_usd),
              objective: customForm.objective,
              as_of: customForm.as_of,
              success_event: customForm.success_event,
              secondary_metric: customForm.secondary_metric || null,
              secondary_operator: customForm.secondary_operator,
              secondary_limit_pct: customForm.secondary_limit_pct ? Number(customForm.secondary_limit_pct) : null,
              question: customForm.question,
              background: backgroundMode,
            };

      const res = await api.runAgent(payload);
      if (res.status === 'queued' || res.status === 'running' || res.deduplicated) {
        setPollingRunId(res.run_id);
      } else {
        setResult(res);
        setRunning(false);
      }
    } catch (err) {
      setError(err.message || 'Failed to run campaign agent.');
      setRunning(false);
    }
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Campaign Analysis</h1>
          <p className="page-subtitle">
            Investigate a scored request or submit a custom campaign request to the autonomous agent.
          </p>
        </div>
        <div className="tabs">
          <button className={`tab-btn ${mode === 'scored' ? 'active' : ''}`} onClick={() => setMode('scored')}>
            Scored Case (500)
          </button>
          <button className={`tab-btn ${mode === 'custom' ? 'active' : ''}`} onClick={() => setMode('custom')}>
            Custom Request
          </button>
        </div>
      </div>

      <form className="card" onSubmit={handleRun}>
        {mode === 'scored' ? (
          <div className="form-grid">
            <div className="field">
              <label>Filter Requests</label>
              <input
                className="input"
                placeholder="Search case_id, campaign_id, or question..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            <div className="field">
              <label>Select Case ({filteredCases.length} matching)</label>
              <select
                className="select"
                value={selectedCaseId}
                onChange={(e) => setSelectedCaseId(e.target.value)}
              >
                {filteredCases.map((c) => (
                  <option key={c.case_id} value={c.case_id}>
                    {c.case_id} · {c.campaign_id} · ${c.budget_usd} ({c.objective})
                  </option>
                ))}
              </select>
            </div>
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div className="form-grid">
              <div className="field">
                <label>Campaign</label>
                <select
                  className="select"
                  value={customForm.campaign_id}
                  onChange={(e) => setCustomForm({ ...customForm, campaign_id: e.target.value })}
                >
                  {campaignsData.campaigns.map((camp) => (
                    <option key={camp.campaign_id} value={camp.campaign_id}>
                      {camp.campaign_id} · {camp.title}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Objective</label>
                <select
                  className="select"
                  value={customForm.objective}
                  onChange={(e) => setCustomForm({ ...customForm, objective: e.target.value })}
                >
                  <option value="cost_per_outcome">cost_per_outcome</option>
                  <option value="max_confirmed_outcomes">max_confirmed_outcomes</option>
                  <option value="net_value">net_value</option>
                </select>
              </div>
              <div className="field">
                <label>Budget (USD)</label>
                <input
                  type="number"
                  min="0"
                  step="1"
                  className="input"
                  value={customForm.budget_usd}
                  onChange={(e) => setCustomForm({ ...customForm, budget_usd: e.target.value })}
                />
              </div>
              <div className="field">
                <label>Evidence Cutoff (as_of)</label>
                <input
                  type="date"
                  className="input"
                  value={customForm.as_of}
                  onChange={(e) => setCustomForm({ ...customForm, as_of: e.target.value })}
                />
              </div>
            </div>
            <div className="field">
              <label>Campaign Question</label>
              <textarea
                className="textarea"
                value={customForm.question}
                onChange={(e) => setCustomForm({ ...customForm, question: e.target.value })}
              />
            </div>
          </div>
        )}

        {mode === 'scored' && activeCase ? (
          <div className="alert alert-info" style={{ marginTop: 12 }}>
            <div><strong>{activeCase.case_id}</strong> ({activeCase.campaign_id}) · Cutoff: <span className="mono">{activeCase.as_of}</span> · Budget: <strong>${activeCase.budget_usd}</strong> · Event: <span className="mono">{activeCase.success_event}</span></div>
            <div style={{ marginTop: 4, color: '#cbd5e1' }}>{activeCase.question}</div>
          </div>
        ) : null}

        <div style={{ marginTop: 14, display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 12 }}>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, color: '#94a3b8' }}>
            <input type="checkbox" checked={backgroundMode} onChange={(e) => setBackgroundMode(e.target.checked)} />
            Run asynchronously in background with status polling
          </label>
          <button type="submit" className="btn btn-primary" disabled={running}>
            {running ? (pollingRunId ? `Investigating (${pollingRunId})...` : 'Running Autonomous Agent...') : 'Start Agent Investigation'}
          </button>
        </div>
      </form>

      {error ? <div className="alert alert-error">{error}</div> : null}

      {result ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <div className="card">
            <div className="card-title">
              <span>Generated Campaign Plan · {result.case_id}</span>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <StatusBadge status={result.operating_mode} />
                <StatusBadge status={result.evaluation?.passed ? 'PASS' : 'FAIL'} label={`Evaluator: ${result.evaluation?.passed ? 'PASS' : 'FAIL'}`} />
                <Link to={`/activity?runId=${result.run_id}`} className="btn" style={{ padding: '4px 10px', fontSize: 12 }}>
                  Inspect Trace ({result.tool_calls_count} tools)
                </Link>
              </div>
            </div>
            <p style={{ margin: '0 0 10px', fontSize: 14 }}>{result.concise_reasoning_summary || result.rationale}</p>
            <div className="alert alert-info">
              <strong>Deterministic Rationale:</strong> {result.rationale}
            </div>
            <div style={{ marginTop: 10, fontSize: 13, color: '#94a3b8' }}>
              <strong>Recommended Next Action:</strong> {result.recommended_next_action}
            </div>
          </div>

          <div className="grid grid-2">
            <div className="card">
              <h3 className="card-title">Budget Allocations (Unallocated: ${result.unallocated_budget_usd})</h3>
              {result.allocations?.length ? (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr><th>Ad Variant</th><th>Scope</th><th>Amount (USD)</th></tr>
                    </thead>
                    <tbody>
                      {result.allocations.map((a, i) => (
                        <tr key={i}>
                          <td className="mono">{a.ad_variant_id}</td>
                          <td className="mono">{a.scope?.scope_id}</td>
                          <td><strong>${Number(a.allocation_usd).toFixed(2)}</strong></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="alert alert-warning">Budget kept unallocated ($0.00 funded) due to missing or failing evidence constraints.</div>
              )}
            </div>

            <div className="card">
              <h3 className="card-title">Missing Information &amp; Sufficiency</h3>
              <div style={{ fontSize: 13, marginBottom: 8 }}>
                Termination: <span className="mono">{result.termination_reason}</span> · Confirmed pairs: <strong>{result.evidence_sufficiency?.confirmed_eligible_pairs ?? 0}</strong>
              </div>
              {result.missing_information?.length ? (
                <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13, color: '#fbbf24' }}>
                  {result.missing_information.map((m, idx) => <li key={idx}>{m}</li>)}
                </ul>
              ) : (
                <div className="badge badge-success">All required evidence confirmed within cutoff</div>
              )}
            </div>
          </div>

          {result.alternatives_considered?.length ? (
            <div className="card">
              <h3 className="card-title">Alternatives Considered ({result.alternatives_considered.length})</h3>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr><th>Ad / Scope</th><th>Status</th><th>Spend</th><th>Outcomes</th><th>Primary</th><th>Secondary</th><th>Reason</th></tr>
                  </thead>
                  <tbody>
                    {result.alternatives_considered.map((alt, i) => (
                      <tr key={i}>
                        <td className="mono">{alt.ad_id} / {alt.scope_id}</td>
                        <td><StatusBadge status={alt.status} /></td>
                        <td>${alt.spend_usd}</td>
                        <td>{alt.outcomes ?? 'null'}</td>
                        <td><StatusBadge status={alt.primary_status} /></td>
                        <td>{alt.secondary_value_pct !== null ? `${alt.secondary_value_pct}%` : '-'} ({alt.secondary_status})</td>
                        <td>{alt.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}

          <div className="grid grid-2">
            <div className="card">
              <h3 className="card-title">Supporting Evidence ({result.evidence_refs?.length || 0})</h3>
              <div className="table-wrap" style={{ maxHeight: 280 }}>
                <table>
                  <thead><tr><th>Source ID</th><th>Supports</th></tr></thead>
                  <tbody>
                    {(result.evidence_refs || []).map((ref, idx) => (
                      <tr key={idx}>
                        <td className="mono">{ref.source_id}</td>
                        <td>{ref.detail}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="card">
              <h3 className="card-title">Creative, A/B Comparisons &amp; ML Advisory</h3>
              {(result.creative_recommendations || []).map((c, idx) => (
                <div key={idx} className="alert" style={{ marginBottom: 8 }}>
                  <strong>Creative ({c.ad_variant_id} · {c.element}):</strong> {c.proposed_change} <span className="mono">[{c.reference}]</span>
                </div>
              ))}
              {(result.comparisons || []).map((comp, idx) => (
                <div key={idx} className="alert alert-info" style={{ marginBottom: 8 }}>
                  <strong>A/B ({comp.status}):</strong> {comp.finding || comp.decision_rule}
                </div>
              ))}
              {result.ml_insights?.available ? (
                <div className="alert" style={{ borderColor: 'rgba(167,139,250,0.4)' }}>
                  <strong>ML Advisory ({result.ml_insights.selected_model}, Projected Only):</strong>{' '}
                  {result.ml_insights.predictions?.length || 0} delivery forecasts, {result.ml_insights.anomalies?.length || 0} funnel anomalies detected.
                </div>
              ) : null}
            </div>
          </div>
        </div>
      ) : null}
    </>
  );
}

