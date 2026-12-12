import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { StatCard } from '../components/StatCard';
import { StatusBadge } from '../components/StatusBadge';
import { api } from '../services/api';

export function DashboardPage({ health, onRefreshHealth }) {
  const [data, setData] = useState(null);
  const [runs, setRuns] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  async function load() {
    setLoading(true);
    setError('');
    try {
      const [dash, runsRes] = await Promise.all([api.dashboard(), api.agentRuns(8)]);
      setData(dash);
      setRuns(runsRes.runs || []);
      onRefreshHealth?.();
    } catch (err) {
      setError(err.message || 'Failed to load dashboard data.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  if (loading && !data) return <div className="card">Loading dashboard metrics from backend...</div>;
  if (error) return <div className="alert alert-error">Error: {error}</div>;
  if (!data) return null;

  const allocationChart = [
    { name: 'Fully Allocated', count: data.allocated_cases - data.partially_allocated_cases },
    { name: 'Partially Allocated', count: data.partially_allocated_cases },
    { name: 'Fully Unallocated', count: data.fully_unallocated_cases },
  ];

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Campaign AI Agent Overview</h1>
          <p className="page-subtitle">
            Real-time metrics across {data.unique_campaigns} client campaigns and {data.total_requests} scored requests.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 10 }}>
          <button className="btn" onClick={load}>Refresh</button>
          <Link to="/analysis" className="btn btn-primary">Run Campaign Agent</Link>
        </div>
      </div>

      <div className="grid grid-4">
        <StatCard
          label="Total Requests"
          value={data.total_requests}
          hint={`${data.processed_requests} processed across ${data.unique_campaigns} campaigns`}
        />
        <StatCard
          label="Allocated Campaigns"
          value={data.allocated_cases}
          hint={`${data.partially_allocated_cases} partial · ${data.fully_unallocated_cases} unallocated`}
          badge={<StatusBadge status="completed" label="Constrained" />}
        />
        <StatCard
          label="Total Allocated Budget"
          value={`$${data.total_allocated_budget_usd.toLocaleString()}`}
          hint={`of $${data.total_requested_budget_usd.toLocaleString()} requested ($${data.total_unallocated_budget_usd.toLocaleString()} unallocated)`}
        />
        <StatCard
          label="Agent Executions"
          value={data.agent_executions_count}
          hint={`Evaluator: ${data.evaluation?.passed ?? 0}/${data.evaluation?.total_cases ?? 500} PASS`}
          badge={<StatusBadge status={health?.status === 'ok' ? 'ok' : 'error'} label={health?.status === 'ok' ? 'API Online' : 'Offline'} />}
        />
      </div>

      <div className="grid grid-2">
        <div className="card">
          <h2 className="card-title">Allocation Breakdown (500 Scored Requests)</h2>
          <div style={{ width: '100%', height: 240 }}>
            <ResponsiveContainer>
              <BarChart data={allocationChart}>
                <CartesianGrid strokeDasharray="3 3" stroke="#273449" />
                <XAxis dataKey="name" stroke="#94a3b8" fontSize={12} />
                <YAxis stroke="#94a3b8" fontSize={12} />
                <Tooltip contentStyle={{ background: '#111827', border: '1px solid #273449' }} />
                <Bar dataKey="count" fill="#38bdf8" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card">
          <h2 className="card-title">System &amp; Evaluation Status</h2>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10, fontSize: 14 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span style={{ color: '#94a3b8' }}>Operating Mode</span>
              <StatusBadge status={data.operating_mode} />
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span style={{ color: '#94a3b8' }}>Active LLM Model</span>
              <span className="mono">{data.configured_model || 'None (Deterministic Fallback)'}</span>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span style={{ color: '#94a3b8' }}>Independent Evaluator</span>
              <span>
                <strong>{data.evaluation?.passed ?? '-'}</strong> PASS / <strong>{data.evaluation?.failed ?? '-'}</strong> FAIL
              </span>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span style={{ color: '#94a3b8' }}>Reference Matches</span>
              <span>{data.evaluation?.reference_match || '-'} · Priced Tests: {data.evaluation?.priced_test_match || '-'}</span>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span style={{ color: '#94a3b8' }}>ML Advisory Model</span>
              <span>
                {data.ml_status?.available
                  ? `${data.ml_status.selected_model} (Beats baseline: ${String(data.ml_status.beats_baseline_mae)})`
                  : 'Not trained'}
              </span>
            </div>
          </div>
        </div>
      </div>

      <div className="card">
        <div className="card-title">
          <span>Recent Autonomous Agent Executions</span>
          <Link to="/activity" style={{ fontSize: 13 }}>View All Activity →</Link>
        </div>
        {runs.length === 0 ? (
          <div className="alert alert-info">
            No interactive agent runs recorded yet. Visit <Link to="/analysis">Campaign Analysis</Link> to investigate a campaign request.
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Run ID</th>
                  <th>Case / Campaign</th>
                  <th>Mode</th>
                  <th>Tools</th>
                  <th>Status</th>
                  <th>Duration</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((r) => (
                  <tr key={r.run_id}>
                    <td className="mono"><Link to={`/activity?runId=${r.run_id}`}>{r.run_id}</Link></td>
                    <td>{r.case_id} ({r.campaign_id})</td>
                    <td><StatusBadge status={r.operating_mode} /></td>
                    <td>{r.tool_calls_count} calls ({r.iterations} iters)</td>
                    <td><StatusBadge status={r.status} /></td>
                    <td>{r.duration_ms} ms</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  );
}
