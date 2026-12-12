import React, { useEffect, useState } from 'react';
import { Download } from 'lucide-react';
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { saasApi } from '../../services/saasApi';
import { StatCard } from '../../components/StatCard';
import { useToast } from '../../components/ui/ToastProvider';

export function AnalyticsReportsPage() {
  const { notify } = useToast();
  const [data, setData] = useState<any>(null);
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');

  async function load() {
    try {
      const res = await saasApi.analyticsOverview({ start_date: startDate, end_date: endDate });
      setData(res);
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  useEffect(() => {
    load();
  }, [startDate, endDate]);

  if (!data) return <div className="card">Loading analytics...</div>;
  const org = data.organization_summary || {};
  const arch = data.archive_performance || {};

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Analytics &amp; Reports</h1>
          <p className="page-subtitle">Organization budget utilization, historical delivery trends, and downloadable CSV / PDF reports.</p>
        </div>
        <div style={{ display: 'flex', gap: 10 }}>
          <button className="btn" onClick={() => saasApi.downloadCsvReport()}><Download size={14} /> Download CSV</button>
          <button className="btn btn-primary" onClick={() => saasApi.downloadPdfReport()}><Download size={14} /> Download PDF</button>
        </div>
      </div>

      <div className="card">
        <div className="form-grid">
          <div className="field"><label>Start Date</label><input className="input" type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} /></div>
          <div className="field"><label>End Date</label><input className="input" type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} /></div>
        </div>
      </div>

      <div className="grid grid-4">
        <StatCard label="Org Campaigns" value={org.campaigns_count ?? 0} />
        <StatCard label="Org Total Budget" value={`$${Number(org.total_budget_usd || 0).toLocaleString()}`} />
        <StatCard label="Budget Utilization" value={`${org.utilization_pct ?? 0}%`} />
        <StatCard label="Archive CPA" value={arch.totals?.overall_cpa_usd ? `$${arch.totals.overall_cpa_usd}` : '-'} />
      </div>

      <div className="grid grid-2">
        <div className="card">
          <h3 className="card-title">Monthly Spend &amp; Outcomes</h3>
          <div style={{ width: '100%', height: 260 }}>
            <ResponsiveContainer>
              <LineChart data={arch.by_month || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e5e9f5" />
                <XAxis dataKey="month" stroke="#646a86" fontSize={11} />
                <YAxis stroke="#646a86" fontSize={11} />
                <Tooltip />
                <Legend />
                <Line type="monotone" dataKey="spend_usd" name="Spend ($)" stroke="#6d4aff" strokeWidth={2} />
                <Line type="monotone" dataKey="confirmed_outcomes" name="Outcomes" stroke="#16a34a" strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card">
          <h3 className="card-title">Platform Breakdown</h3>
          <div style={{ width: '100%', height: 260 }}>
            <ResponsiveContainer>
              <BarChart data={arch.by_platform || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e5e9f5" />
                <XAxis dataKey="platform" stroke="#646a86" fontSize={11} />
                <YAxis stroke="#646a86" fontSize={11} />
                <Tooltip />
                <Legend />
                <Bar dataKey="spend_usd" name="Spend ($)" fill="#6d4aff" radius={[4, 4, 0, 0]} />
                <Bar dataKey="confirmed_outcomes" name="Outcomes" fill="#3b82f6" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </>
  );
}

