import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Activity, AlertTriangle, CheckCircle2, Coins, Database, Layers, Server, ShieldAlert } from 'lucide-react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { hartsApi } from '../../services/saasApi';
import { useToast } from '../../components/ui/ToastProvider';
import { HartsAddDatasetButton } from '../../components/harts/HartsAddDatasetModal';

export function HartsOverviewPage() {
  const { notify } = useToast();
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  async function load() {
    setLoading(true);
    try {
      const res = await hartsApi.overview();
      setData(res);
    } catch (err: any) {
      notify(err.message || 'Failed to load Harts Dataset overview', 'error');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function handleResolveAlert(id: string) {
    try {
      await hartsApi.resolveAlert(id);
      notify('Alert resolved', 'success');
      load();
    } catch (err: any) {
      notify(err.message || 'Failed to resolve alert', 'error');
    }
  }

  if (loading) return <div className="card">Loading Harts Dataset platform overview...</div>;
  const kpis = data?.kpis || {};
  const layers = data?.medallion_layers || {};
  const finops = data?.finops || {};
  const alerts = data?.alerts || [];

  const layerChartData = [
    { layer: 'Bronze (Raw)', count: layers.bronze || 0 },
    { layer: 'Silver (Clean)', count: layers.silver || 0 },
    { layer: 'Gold (Analytics)', count: layers.gold || 0 },
  ];

  return (
    <div style={{ display: 'grid', gap: 20 }}>
      <div className="page-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <div>
          <h1 style={{ margin: 0, fontSize: 24 }}>Harts Dataset — Autonomous Data Engineering</h1>
          <p style={{ margin: '4px 0 0', color: 'var(--muted)' }}>
            Medallion Lakehouse (Bronze / Silver / Gold), DuckDB Analytical Warehouse, 21-Agent Orchestration & FinOps.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <HartsAddDatasetButton onAdded={() => load()} />
          <Link to="/app/harts/sources" className="btn btn-secondary">Connect Data Source</Link>
          <Link to="/app/harts/ai-workspace" className="btn btn-primary">Open 21-Agent AI Workspace</Link>
        </div>
      </div>

      <div className="stats-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: 14 }}>
        <div className="card stat-card">
          <div style={{ display: 'flex', justifyContent: 'space-between', color: 'var(--muted)', fontSize: 13 }}>
            <span>Datasets in Lakehouse</span><Database size={16} />
          </div>
          <div style={{ fontSize: 26, fontWeight: 700, marginTop: 6 }}>{kpis.total_datasets ?? 0}</div>
          <div style={{ fontSize: 12, color: 'var(--muted)' }}>{(kpis.total_rows ?? 0).toLocaleString()} total rows</div>
        </div>
        <div className="card stat-card">
          <div style={{ display: 'flex', justifyContent: 'space-between', color: 'var(--muted)', fontSize: 13 }}>
            <span>Avg Quality Score</span><Activity size={16} />
          </div>
          <div style={{ fontSize: 26, fontWeight: 700, marginTop: 6 }}>
            {kpis.avg_quality_score !== null && kpis.avg_quality_score !== undefined ? `${kpis.avg_quality_score}/100` : 'N/A'}
          </div>
          <div style={{ fontSize: 12, color: 'var(--muted)' }}>8-dimension quality engine</div>
        </div>
        <div className="card stat-card">
          <div style={{ display: 'flex', justifyContent: 'space-between', color: 'var(--muted)', fontSize: 13 }}>
            <span>Warehouse Tables</span><Server size={16} />
          </div>
          <div style={{ fontSize: 26, fontWeight: 700, marginTop: 6 }}>{kpis.warehouse_tables ?? 0}</div>
          <div style={{ fontSize: 12, color: 'var(--muted)' }}>{kpis.pipelines ?? 0} ETL/ELT pipelines</div>
        </div>
        <div className="card stat-card">
          <div style={{ display: 'flex', justifyContent: 'space-between', color: 'var(--muted)', fontSize: 13 }}>
            <span>FinOps Monthly Est.</span><Coins size={16} />
          </div>
          <div style={{ fontSize: 26, fontWeight: 700, marginTop: 6 }}>
            ${((finops.estimated_monthly_storage_usd || 0) + (finops.pipeline_compute_usd || 0)).toFixed(4)}
          </div>
          <div style={{ fontSize: 12, color: 'var(--muted)' }}>{((finops.storage_bytes || 0) / 1024).toFixed(1)} KB stored</div>
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: 16 }}>
        <div className="card">
          <h3 style={{ marginTop: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
            <Layers size={18} /> Medallion Lakehouse Distribution
          </h3>
          <div style={{ height: 220 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={layerChartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.2)" />
                <XAxis dataKey="layer" />
                <YAxis allowDecimals={false} />
                <Tooltip />
                <Bar dataKey="count" fill="#6366f1" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card">
          <h3 style={{ marginTop: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
            <ShieldAlert size={18} /> Monitoring & Observability Alerts ({kpis.open_alerts ?? 0} open)
          </h3>
          {alerts.length === 0 ? (
            <div style={{ color: 'var(--muted)', padding: '20px 0' }}>
              <CheckCircle2 size={18} style={{ verticalAlign: 'middle', marginRight: 6, color: '#10b981' }} />
              No active quality or security alerts.
            </div>
          ) : (
            <div style={{ display: 'grid', gap: 10, maxHeight: 220, overflowY: 'auto' }}>
              {alerts.map((a: any) => (
                <div key={a.id} style={{ padding: 10, borderRadius: 8, border: '1px solid var(--border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10 }}>
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 13, display: 'flex', alignItems: 'center', gap: 6 }}>
                      <AlertTriangle size={14} color={a.severity === 'critical' ? '#ef4444' : '#f59e0b'} />
                      {a.alert_type} ({a.severity})
                    </div>
                    <div style={{ fontSize: 12, color: 'var(--muted)' }}>{a.message}</div>
                  </div>
                  {a.status === 'open' ? (
                    <button className="btn btn-secondary" style={{ fontSize: 12, padding: '4px 10px' }} onClick={() => handleResolveAlert(a.id)}>
                      Resolve
                    </button>
                  ) : (
                    <span className="badge">resolved</span>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
