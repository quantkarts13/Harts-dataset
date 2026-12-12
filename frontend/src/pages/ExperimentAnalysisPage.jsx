import React, { useEffect, useState } from 'react';
import { StatCard } from '../components/StatCard';
import { StatusBadge } from '../components/StatusBadge';
import { api } from '../services/api';

export function ExperimentAnalysisPage() {
  const [data, setData] = useState(null);
  const [tab, setTab] = useState('analyzed');
  const [statusFilter, setStatusFilter] = useState('all');
  const [error, setError] = useState('');

  useEffect(() => {
    api.experiments().then(setData).catch((err) => setError(err.message));
  }, []);

  if (error) return <div className="alert alert-error">{error}</div>;
  if (!data) return <div className="card">Loading A/B experiment records...</div>;

  const analyzed = (data.analyzed_experiments || []).filter((item) =>
    statusFilter === 'all' ? true : item.experiment_status === statusFilter
  );

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Experiment Analysis</h1>
          <p className="page-subtitle">
            Distinguishing completed, pending, secondary-failing, and proposed A/B comparisons.
          </p>
        </div>
        <div className="tabs">
          <button className={`tab-btn ${tab === 'analyzed' ? 'active' : ''}`} onClick={() => setTab('analyzed')}>
            Recorded Comparisons ({data.analyzed_count})
          </button>
          <button className={`tab-btn ${tab === 'proposed' ? 'active' : ''}`} onClick={() => setTab('proposed')}>
            Proposed Experiments ({data.proposed_count})
          </button>
        </div>
      </div>

      <div className="grid grid-4">
        <StatCard label="Recorded A/B Tests" value={data.analyzed_count} />
        <StatCard label="Completed & Passing" value={data.status_counts?.completed || 0} badge={<StatusBadge status="completed" />} />
        <StatCard label="Pending / Incomplete" value={data.status_counts?.pending || 0} badge={<StatusBadge status="pending" />} />
        <StatCard
          label="Constraint Failed / Mixed"
          value={(data.status_counts?.failed_constraint || 0) + (data.status_counts?.mixed_arm_constraint_fail || 0)}
          badge={<StatusBadge status="failed_constraint" />}
        />
      </div>

      {tab === 'analyzed' ? (
        <div className="card">
          <div className="card-title">
            <span>Recorded A/B Comparisons</span>
            <select
              className="select"
              style={{ width: 220 }}
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="all">All Statuses</option>
              <option value="completed">Completed</option>
              <option value="pending">Pending</option>
              <option value="mixed_arm_constraint_fail">Mixed Arm Fail</option>
              <option value="failed_constraint">Failed Constraint</option>
            </select>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Comparison ID</th>
                  <th>Campaign / Sample</th>
                  <th>Status</th>
                  <th>Arms &amp; Varied</th>
                  <th>Statistical Finding</th>
                </tr>
              </thead>
              <tbody>
                {analyzed.map((exp) => (
                  <tr key={exp.comparison_id}>
                    <td className="mono">{exp.comparison_id}</td>
                    <td className="mono">{exp.campaign_id} ({exp.sample_case_id})</td>
                    <td><StatusBadge status={exp.experiment_status} /></td>
                    <td>
                      <div><strong>Arms:</strong> {(exp.arms || []).join(' vs ')}</div>
                      <div style={{ fontSize: 12, color: '#94a3b8' }}><strong>Varied:</strong> {(exp.varied || []).join('; ')}</div>
                    </td>
                    <td style={{ maxWidth: 480 }}>{exp.finding}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        <div className="card">
          <h2 className="card-title">Proposed Future A/B Tests ({data.proposed_count})</h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Case / Campaign</th>
                  <th>Varied Element</th>
                  <th>Arms</th>
                  <th>Cost vs Residual Budget</th>
                  <th>Decision Rule</th>
                </tr>
              </thead>
              <tbody>
                {(data.proposed_experiments || []).map((p, idx) => (
                  <tr key={`${p.case_id}-${idx}`}>
                    <td className="mono">{p.case_id} ({p.campaign_id})</td>
                    <td>{(p.varied || []).join(', ')}</td>
                    <td>{(p.arms || []).join(' vs ')}</td>
                    <td>
                      {p.estimated_cost_usd !== undefined && p.estimated_cost_usd !== null ? (
                        <div>
                          <div>Cost: <strong>${p.estimated_cost_usd}</strong> · Avail: ${p.available_for_test_usd}</div>
                          <StatusBadge status={p.fits_budget ? 'PASS' : 'FAIL'} label={p.fits_budget ? 'Fits Budget' : `Shortfall $${p.shortfall_usd}`} />
                        </div>
                      ) : (
                        <span style={{ color: '#94a3b8' }}>No explicit price in request</span>
                      )}
                    </td>
                    <td style={{ maxWidth: 360 }}>{p.decision_rule}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}

