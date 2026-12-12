import React, { useEffect, useState } from 'react';
import { StatCard } from '../components/StatCard';
import { StatusBadge } from '../components/StatusBadge';
import { api } from '../services/api';

export function EvaluationPage() {
  const [data, setData] = useState(null);
  const [running, setRunning] = useState(false);
  const [filterText, setFilterText] = useState('');
  const [error, setError] = useState('');

  async function load() {
    setError('');
    try {
      const res = await api.evaluation({ sample_limit: 15, verdict_limit: 200 });
      setData(res);
    } catch (err) {
      setError(err.message);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function handleRunEvaluator() {
    setRunning(true);
    setError('');
    try {
      const res = await api.runEvaluation();
      setData(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setRunning(false);
    }
  }

  if (error && !data) return <div className="alert alert-error">{error}</div>;
  if (!data) return <div className="card">Loading independent evaluator results...</div>;

  const summary = data.summary || {};
  const agentEval = data.agent_evaluation || {};
  const ml = data.ml_validation || {};
  const verdicts = (data.verdicts || []).filter((v) =>
    !filterText.trim()
      ? true
      : v.case_id.toLowerCase().includes(filterText.toLowerCase()) ||
        v.findings.toLowerCase().includes(filterText.toLowerCase())
  );

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Independent Evaluation</h1>
          <p className="page-subtitle">
            Verified integrity checks, 37 worked references, autonomous tool-selection checks (A–J), and ML validation.
          </p>
        </div>
        <button className="btn btn-primary" onClick={handleRunEvaluator} disabled={running}>
          {running ? 'Running Full Evaluator...' : 'Re-run Independent Evaluator'}
        </button>
      </div>

      {error ? <div className="alert alert-error">{error}</div> : null}

      <div className="grid grid-4">
        <StatCard label="Scored Cases" value={summary.total_cases ?? 500} hint="From marketing_requests.csv" />
        <StatCard label="PASS / FAIL" value={`${summary.passed ?? 0} / ${summary.failed ?? 0}`} badge={<StatusBadge status={(summary.failed || 0) === 0 ? 'PASS' : 'FAIL'} />} />
        <StatCard label="Reference Matches" value={summary.reference_match || '-'} hint={`Priced tests: ${summary.priced_test_match || '-'}`} />
        <StatCard
          label="Agent Audit Sample"
          value={`${agentEval.passed ?? 0}/${agentEval.cases_evaluated ?? 0}`}
          hint="Checks A–J (Tooling, Cutoff, Safety, Mode)"
        />
      </div>

      <div className="grid grid-2">
        <div className="card">
          <h2 className="card-title">ML Model Validation (Leakage-Free Temporal Holdout)</h2>
          {ml.available ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8, fontSize: 13 }}>
              <div><strong>Selected Model:</strong> {ml.selected_efficiency_model} (Beats baseline MAE: <StatusBadge status={ml.beats_baseline_mae ? 'PASS' : 'FAIL'} />)</div>
              <div><strong>Dataset:</strong> {ml.dataset_rows} settled deliveries across {ml.unique_campaigns} campaigns</div>
              <div><strong>Temporal Split:</strong> Train ≤ {ml.temporal_split?.train_max_date} ({ml.temporal_split?.train_rows} rows) · Test ≥ {ml.temporal_split?.test_min_date} ({ml.temporal_split?.test_rows} rows)</div>
              <div><strong>Median Baseline MAE / RMSE:</strong> {ml.baselines_temporal_test?.median_predictor?.mae} / {ml.baselines_temporal_test?.median_predictor?.rmse}</div>
              <div><strong>Selected Model MAE / RMSE / R²:</strong> {ml.models_temporal_test?.[ml.selected_efficiency_model]?.mae} / {ml.models_temporal_test?.[ml.selected_efficiency_model]?.rmse} / {ml.models_temporal_test?.[ml.selected_efficiency_model]?.r2}</div>
              <div><strong>5-Fold Campaign GroupKFold MAE:</strong> {ml.group_kfold_campaign_cv?.model_mean_mae} vs baseline {ml.group_kfold_campaign_cv?.median_baseline_mean_mae}</div>
              <div><strong>Anomaly Detector (IsolationForest):</strong> {ml.anomaly_detector?.temporal_test_flagged_rate * 100}% flagged on holdout</div>
            </div>
          ) : (
            <div className="alert alert-warning">ML validation metadata unavailable.</div>
          )}
        </div>

        <div className="card">
          <h2 className="card-title">Autonomous Agent Checks (Sample {agentEval.cases_evaluated || 0})</h2>
          <div className="table-wrap" style={{ maxHeight: 260 }}>
            <table>
              <thead><tr><th>Case</th><th>Verdict</th><th>Tools</th><th>Termination</th></tr></thead>
              <tbody>
                {(agentEval.sample_results || []).map((item) => (
                  <tr key={item.case_id}>
                    <td className="mono">{item.case_id}</td>
                    <td><StatusBadge status={item.passed ? 'PASS' : 'FAIL'} /></td>
                    <td>{item.tools_called?.length || 0}</td>
                    <td className="mono">{item.termination_reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div className="card">
        <div className="card-title">
          <span>Scored Per-Case Verdicts ({verdicts.length} shown)</span>
          <input
            className="input"
            style={{ width: 260 }}
            placeholder="Filter by case_id or finding..."
            value={filterText}
            onChange={(e) => setFilterText(e.target.value)}
          />
        </div>
        <div className="table-wrap" style={{ maxHeight: 420 }}>
          <table>
            <thead><tr><th>Case ID</th><th>Verdict</th><th>Findings &amp; Decision</th></tr></thead>
            <tbody>
              {verdicts.map((v) => (
                <tr key={v.case_id}>
                  <td className="mono">{v.case_id}</td>
                  <td><StatusBadge status={v.verdict} /></td>
                  <td>{v.findings}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}

