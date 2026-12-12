import React, { useEffect, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { StatCard } from '../components/StatCard';
import { api } from '../services/api';

export function CampaignPerformancePage() {
  const [perf, setPerf] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    api.performance().then(setPerf).catch((err) => setError(err.message));
  }, []);

  if (error) return <div className="alert alert-error">{error}</div>;
  if (!perf) return <div className="card">Loading performance analytics...</div>;

  const t = perf.totals || {};

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Campaign Performance Analytics</h1>
          <p className="page-subtitle">
            Historical delivery spend, qualifying outcomes, CPA, and supported ROAS across {t.unique_deliveries} unique deliveries.
          </p>
        </div>
      </div>

      <div className="grid grid-4">
        <StatCard label="Total Historical Spend" value={`$${Number(t.total_spend_usd || 0).toLocaleString()}`} hint={`${t.total_impressions?.toLocaleString()} impressions`} />
        <StatCard label="Confirmed Outcomes" value={Number(t.total_confirmed_outcomes || 0).toLocaleString()} hint={`${t.total_clicks?.toLocaleString()} total clicks`} />
        <StatCard label="Overall CPA" value={t.overall_cpa_usd ? `$${t.overall_cpa_usd}` : 'N/A'} hint="Spend per confirmed outcome" />
        <StatCard label="Supported ROAS" value={t.overall_roas_supported_only ? `${t.overall_roas_supported_only}x` : 'N/A'} hint="Only where outcome value is defined" />
      </div>

      <div className="alert alert-info">{t.roas_note}</div>

      <div className="grid grid-2">
        <div className="card">
          <h2 className="card-title">Monthly Spend &amp; Confirmed Outcomes</h2>
          <div style={{ width: '100%', height: 280 }}>
            <ResponsiveContainer>
              <LineChart data={perf.by_month || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#273449" />
                <XAxis dataKey="month" stroke="#94a3b8" fontSize={12} />
                <YAxis stroke="#94a3b8" fontSize={12} />
                <Tooltip contentStyle={{ background: '#111827', border: '1px solid #273449' }} />
                <Legend />
                <Line type="monotone" dataKey="spend_usd" name="Spend ($)" stroke="#38bdf8" strokeWidth={2} />
                <Line type="monotone" dataKey="confirmed_outcomes" name="Outcomes" stroke="#22c55e" strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card">
          <h2 className="card-title">Platform Spend vs Outcomes</h2>
          <div style={{ width: '100%', height: 280 }}>
            <ResponsiveContainer>
              <BarChart data={perf.by_platform || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#273449" />
                <XAxis dataKey="platform" stroke="#94a3b8" fontSize={12} />
                <YAxis stroke="#94a3b8" fontSize={12} />
                <Tooltip contentStyle={{ background: '#111827', border: '1px solid #273449' }} />
                <Legend />
                <Bar dataKey="spend_usd" name="Spend ($)" fill="#38bdf8" radius={[4, 4, 0, 0]} />
                <Bar dataKey="confirmed_outcomes" name="Outcomes" fill="#a78bfa" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="card">
        <h2 className="card-title">Campaign Comparison Table ({perf.by_campaign?.length || 0} Campaigns)</h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Campaign</th>
                <th>Deliveries</th>
                <th>Spend</th>
                <th>Impressions</th>
                <th>Clicks</th>
                <th>CTR</th>
                <th>Outcomes</th>
                <th>CPA</th>
                <th>ROAS</th>
              </tr>
            </thead>
            <tbody>
              {(perf.by_campaign || []).map((c) => (
                <tr key={c.campaign_id}>
                  <td className="mono">{c.campaign_id}</td>
                  <td>{c.deliveries_count}</td>
                  <td>${c.spend_usd.toFixed(2)}</td>
                  <td>{c.impressions.toLocaleString()}</td>
                  <td>{c.clicks.toLocaleString()}</td>
                  <td>{c.ctr_pct !== null ? `${c.ctr_pct}%` : '-'}</td>
                  <td>{c.confirmed_outcomes}</td>
                  <td>{c.cpa_usd !== null ? `$${c.cpa_usd.toFixed(2)}` : '-'}</td>
                  <td>{c.roas !== null ? `${c.roas.toFixed(2)}x` : 'N/A (no value)'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}

