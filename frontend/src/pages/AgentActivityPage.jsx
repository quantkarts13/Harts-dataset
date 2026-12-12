import React, { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { StatusBadge } from '../components/StatusBadge';
import { api } from '../services/api';

export function AgentActivityPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [runs, setRuns] = useState([]);
  const [tools, setTools] = useState([]);
  const [selectedRunId, setSelectedRunId] = useState(searchParams.get('runId') || '');
  const [trace, setTrace] = useState(null);
  const [error, setError] = useState('');

  async function loadRuns() {
    try {
      const [runsRes, toolsRes] = await Promise.all([api.agentRuns(50), api.tools()]);
      const list = runsRes.runs || [];
      setRuns(list);
      setTools(toolsRes.tools || []);
      const targetId = selectedRunId || list[0]?.run_id || '';
      if (targetId) {
        setSelectedRunId(targetId);
      }
    } catch (err) {
      setError(err.message);
    }
  }

  useEffect(() => {
    loadRuns();
  }, []);

  useEffect(() => {
    if (!selectedRunId) return;
    api.agentRunTrace(selectedRunId).then(setTrace).catch((err) => setError(err.message));
  }, [selectedRunId]);

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Agent Activity &amp; Execution Traces</h1>
          <p className="page-subtitle">
            Inspect autonomous investigation iterations, dynamic tool calls, inputs, retrieved evidence, and termination status.
          </p>
        </div>
        <button className="btn" onClick={loadRuns}>Refresh Runs</button>
      </div>

      {error ? <div className="alert alert-error">{error}</div> : null}

      <div className="grid grid-2">
        <div className="card">
          <h2 className="card-title">Execution History ({runs.length})</h2>
          {runs.length === 0 ? (
            <div className="alert alert-info">No agent executions found yet. Run an analysis first.</div>
          ) : (
            <div className="table-wrap" style={{ maxHeight: 420 }}>
              <table>
                <thead><tr><th>Run ID</th><th>Case</th><th>Mode</th><th>Status</th><th>Tools</th></tr></thead>
                <tbody>
                  {runs.map((r) => (
                    <tr
                      key={r.run_id}
                      onClick={() => {
                        setSelectedRunId(r.run_id);
                        setSearchParams({ runId: r.run_id });
                      }}
                      style={{ cursor: 'pointer', background: r.run_id === selectedRunId ? 'rgba(56,189,248,0.08)' : undefined }}
                    >
                      <td className="mono">{r.run_id}</td>
                      <td>{r.case_id}</td>
                      <td><StatusBadge status={r.operating_mode} /></td>
                      <td><StatusBadge status={r.status} /></td>
                      <td>{r.tool_calls_count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="card">
          <h2 className="card-title">Registered Dynamic Tools ({tools.length})</h2>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8, maxHeight: 420, overflowY: 'auto' }}>
            {tools.map((t) => (
              <div key={t.name} className="alert" style={{ padding: 10 }}>
                <div className="mono" style={{ fontWeight: 700, color: '#38bdf8' }}>{t.name}</div>
                <div style={{ fontSize: 12, color: '#cbd5e1', marginTop: 2 }}>{t.description}</div>
                <div style={{ fontSize: 11, color: '#94a3b8', marginTop: 4 }}>
                  Sources: {(t.evidence_sources || []).join(', ')}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {trace ? (
        <div className="card">
          <div className="card-title">
            <span>Execution Trace · {trace.run_id} ({trace.case_id})</span>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <StatusBadge status={trace.status} />
              <StatusBadge status={trace.operating_mode} />
              <span className="badge badge-muted">Termination: {trace.termination_reason}</span>
              <span className="badge badge-muted">{trace.duration_ms} ms</span>
            </div>
          </div>

          <div className="timeline">
            {(trace.steps || []).map((step) => (
              <div key={step.id} className="timeline-step">
                <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                  <div>
                    <strong>Iteration {step.iteration}:</strong> <span className="mono" style={{ color: '#38bdf8' }}>{step.tool_name}</span>
                  </div>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <StatusBadge status={step.status} />
                    <span className="badge badge-muted">{step.selection_source}</span>
                    <span className="badge badge-muted">{step.duration_ms} ms</span>
                  </div>
                </div>
                <div style={{ fontSize: 13, color: '#cbd5e1', marginTop: 4 }}>{step.concise_reason}</div>
                <div style={{ fontSize: 13, marginTop: 4 }}><strong>Result:</strong> {step.summary}</div>
                <div className="mono" style={{ color: '#94a3b8', marginTop: 4 }}>
                  Args: {JSON.stringify(step.arguments)} · Evidence IDs ({step.evidence_ids?.length || 0}): {(step.evidence_ids || []).slice(0, 8).join(', ')}
                </div>
                {step.error ? <div className="alert alert-error" style={{ marginTop: 6 }}>{step.error}</div> : null}
              </div>
            ))}
          </div>
        </div>
      ) : null}
    </>
  );
}

