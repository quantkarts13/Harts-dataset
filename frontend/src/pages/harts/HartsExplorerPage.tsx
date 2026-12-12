import React, { useEffect, useState } from 'react';
import { BarChart3, Download, Play, Table } from 'lucide-react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { hartsApi } from '../../services/saasApi';
import { useToast } from '../../components/ui/ToastProvider';
import { HartsAddDatasetButton } from '../../components/harts/HartsAddDatasetModal';

export function HartsExplorerPage() {
  const { notify } = useToast();
  const [datasets, setDatasets] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState<string>('');
  const [preview, setPreview] = useState<any>(null);
  const [profile, setProfile] = useState<any>(null);

  async function loadDatasets() {
    try {
      const res = await hartsApi.datasets();
      const list = res.datasets || [];
      setDatasets(list);
      if (list.length > 0 && !selectedId) setSelectedId(list[0].id);
    } catch (err: any) {
      notify(err.message || 'Failed to load datasets', 'error');
    }
  }

  async function loadSelected(id: string) {
    if (!id) return;
    try {
      const [prev, prof] = await Promise.all([hartsApi.datasetPreview(id, 30), hartsApi.getProfile(id)]);
      setPreview(prev);
      setProfile(prof.profile);
    } catch (err: any) {
      notify(err.message || 'Failed to load dataset preview', 'error');
    }
  }

  useEffect(() => {
    loadDatasets();
  }, []);

  useEffect(() => {
    if (selectedId) loadSelected(selectedId);
  }, [selectedId]);

  async function handleRunProfile() {
    if (!selectedId) return;
    try {
      const res = await hartsApi.runProfile(selectedId);
      setProfile(res);
      notify('EDA Profiling completed', 'success');
    } catch (err: any) {
      notify(err.message || 'Profiling failed', 'error');
    }
  }

  const activeDs = datasets.find((d) => d.id === selectedId);
  const numericCols = (profile?.summary?.columns || []).filter((c: any) => c.kind === 'numeric' && c.histogram?.length);

  return (
    <div style={{ display: 'grid', gap: 20 }}>
      <div className="page-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <div>
          <h1 style={{ margin: 0, fontSize: 24 }}>Dataset Explorer & EDA Profiling</h1>
          <p style={{ margin: '4px 0 0', color: 'var(--muted)' }}>
            Inspect schemas, row previews, statistical distributions, correlations, and export to CSV, Excel, JSON, or Parquet.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <select className="input" style={{ minWidth: 220 }} value={selectedId} onChange={(e) => setSelectedId(e.target.value)}>
            {datasets.length === 0 && <option value="">No datasets</option>}
            {datasets.map((d) => (
              <option key={d.id} value={d.id}>{d.name} ({d.current_layer} · {d.row_count} rows)</option>
            ))}
          </select>
          <HartsAddDatasetButton
            compact
            onAdded={(newId) => {
              loadDatasets().then(() => { if (newId) setSelectedId(newId); });
            }}
          />
          <button className="btn btn-primary" disabled={!selectedId} onClick={handleRunProfile}>
            <Play size={14} /> Run EDA Profile
          </button>
          {selectedId && (
            <>
              <button className="btn btn-secondary" onClick={() => hartsApi.exportDataset(selectedId, 'csv', `${activeDs?.name || 'data'}.csv`)}><Download size={14} /> CSV</button>
              <button className="btn btn-secondary" onClick={() => hartsApi.exportDataset(selectedId, 'xlsx', `${activeDs?.name || 'data'}.xlsx`)}><Download size={14} /> Excel</button>
              <button className="btn btn-secondary" onClick={() => hartsApi.exportDataset(selectedId, 'parquet', `${activeDs?.name || 'data'}.parquet`)}><Download size={14} /> Parquet</button>
            </>
          )}
        </div>
      </div>

      {profile?.summary && (
        <div style={{ display: 'grid', gap: 16 }}>
          <div className="card">
            <h3 style={{ marginTop: 0, display: 'flex', alignItems: 'center', gap: 8 }}><BarChart3 size={18} /> EDA Statistical Summary</h3>
            <div style={{ display: 'flex', gap: 20, flexWrap: 'wrap', marginBottom: 14, fontSize: 14 }}>
              <span><strong>Rows:</strong> {profile.summary.row_count}</span>
              <span><strong>Columns:</strong> {profile.summary.column_count}</span>
              <span><strong>Duplicates:</strong> {profile.summary.duplicate_rows}</span>
              <span><strong>Completeness:</strong> {profile.summary.completeness_pct}%</span>
            </div>
            <div style={{ overflowX: 'auto' }}>
              <table className="table">
                <thead>
                  <tr><th>Column</th><th>Type</th><th>Missing</th><th>Unique</th><th>Mean / Top</th><th>Std / Outliers</th></tr>
                </thead>
                <tbody>
                  {profile.summary.columns.map((c: any) => (
                    <tr key={c.name}>
                      <td><strong>{c.name}</strong></td>
                      <td>{c.dtype}</td>
                      <td>{c.missing_count} ({c.missing_pct}%)</td>
                      <td>{c.unique_count}</td>
                      <td>{c.kind === 'numeric' ? `${c.mean} (med ${c.median})` : c.top_values?.[0]?.value || '-'}</td>
                      <td>{c.kind === 'numeric' ? `std ${c.std} · ${c.outlier_count} outliers` : '-'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {numericCols.length > 0 && (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: 16 }}>
              {numericCols.slice(0, 2).map((col: any) => (
                <div className="card" key={col.name}>
                  <h4 style={{ marginTop: 0 }}>Distribution: {col.name}</h4>
                  <div style={{ height: 200 }}>
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={col.histogram}>
                        <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.2)" />
                        <XAxis dataKey="bin" tick={{ fontSize: 10 }} />
                        <YAxis allowDecimals={false} />
                        <Tooltip />
                        <Bar dataKey="count" fill="#8b5cf6" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {preview && (
        <div className="card">
          <h3 style={{ marginTop: 0, display: 'flex', alignItems: 'center', gap: 8 }}><Table size={18} /> Data Preview ({preview.layer} layer · showing {preview.rows.length} of {preview.total_rows} rows)</h3>
          <div style={{ overflowX: 'auto' }}>
            <table className="table">
              <thead>
                <tr>{preview.columns.map((c: string) => <th key={c}>{c}</th>)}</tr>
              </thead>
              <tbody>
                {preview.rows.map((row: any, idx: number) => (
                  <tr key={idx}>{preview.columns.map((c: string) => <td key={c}>{String(row[c] ?? '')}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
