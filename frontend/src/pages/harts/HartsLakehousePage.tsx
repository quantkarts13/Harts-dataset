import React, { useEffect, useState } from 'react';
import { History, Layers, Play, RotateCcw, Server, Terminal } from 'lucide-react';
import { hartsApi } from '../../services/saasApi';
import { useToast } from '../../components/ui/ToastProvider';
import { HartsAddDatasetButton } from '../../components/harts/HartsAddDatasetModal';

export function HartsLakehousePage() {
  const { notify } = useToast();
  const [datasets, setDatasets] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState('');
  const [detail, setDetail] = useState<any>(null);
  const [whTables, setWhTables] = useState<any[]>([]);
  const [tableName, setTableName] = useState('fact_analytics');
  const [modelType, setModelType] = useState('fact');
  const [sql, setSql] = useState('SELECT * FROM fact_analytics LIMIT 25');
  const [queryResult, setQueryResult] = useState<any>(null);

  async function loadAll(dsId = selectedId) {
    const [dRes, wRes] = await Promise.all([hartsApi.datasets(), hartsApi.warehouseTables()]);
    const list = dRes.datasets || [];
    setDatasets(list);
    const activeId = dsId || list[0]?.id || '';
    if (activeId && !dsId) setSelectedId(activeId);
    setWhTables(wRes.tables || []);
    if (activeId) {
      const det = await hartsApi.datasetDetail(activeId);
      setDetail(det);
    }
    if ((wRes.tables || []).length > 0 && sql === 'SELECT * FROM fact_analytics LIMIT 25') {
      setSql(`SELECT * FROM "${wRes.tables[0].table_name}" LIMIT 25`);
    }
  }

  useEffect(() => {
    loadAll();
  }, []);

  useEffect(() => {
    if (selectedId) hartsApi.datasetDetail(selectedId).then(setDetail);
  }, [selectedId]);

  async function handlePublish(e: React.FormEvent) {
    e.preventDefault();
    try {
      const res = await hartsApi.publishWarehouse({ dataset_id: selectedId, table_name: tableName, model_type: modelType });
      notify(`Published '${res.table_name}' (${res.row_count} rows) to DuckDB Warehouse`, 'success');
      setSql(`SELECT * FROM "${res.table_name}" LIMIT 25`);
      loadAll(selectedId);
    } catch (err: any) {
      notify(err.message || 'Publish failed', 'error');
    }
  }

  async function handleRunSql(e: React.FormEvent) {
    e.preventDefault();
    try {
      const res = await hartsApi.queryWarehouse(sql, 200);
      setQueryResult(res);
    } catch (err: any) {
      notify(err.message || 'Query error', 'error');
    }
  }

  async function handleRollback(versionId: string) {
    try {
      const res = await hartsApi.rollbackDataset(selectedId, versionId);
      notify(`Rolled back to new snapshot v${res.version_number} (${res.layer})`, 'success');
      loadAll(selectedId);
    } catch (err: any) {
      notify(err.message || 'Rollback failed', 'error');
    }
  }

  return (
    <div style={{ display: 'grid', gap: 20 }}>
      <div className="page-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <div>
          <h1 style={{ margin: 0, fontSize: 24 }}>Medallion Lakehouse & DuckDB SQL Warehouse</h1>
          <p style={{ margin: '4px 0 0', color: 'var(--muted)' }}>
            Inspect Bronze/Silver/Gold Parquet snapshots, roll back versions, publish Star Schema tables, and run read-only analytical SQL.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <select className="input" value={selectedId} onChange={(e) => setSelectedId(e.target.value)}>
            {datasets.length === 0 && <option value="">No datasets</option>}
            {datasets.map((d) => <option key={d.id} value={d.id}>{d.name} ({d.current_layer})</option>)}
          </select>
          <HartsAddDatasetButton compact onAdded={(newId) => { loadAll(newId); if (newId) setSelectedId(newId); }} />
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: 16 }}>
        <div className="card">
          <h3 style={{ marginTop: 0, display: 'flex', alignItems: 'center', gap: 8 }}><History size={18} /> Immutable Snapshots & Rollback</h3>
          {detail?.versions?.length ? (
            <div style={{ display: 'grid', gap: 8, maxHeight: 240, overflowY: 'auto' }}>
              {detail.versions.map((v: any) => (
                <div key={v.id} style={{ padding: 10, border: '1px solid var(--border)', borderRadius: 8, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <div style={{ fontSize: 13 }}>
                    <strong>v{v.version_number}</strong> <span className="badge">{v.layer}</span> · {v.row_count} rows
                    <div style={{ fontSize: 11, color: 'var(--muted)' }}>{v.operation_summary} · sha256:{v.checksum_sha256.slice(0, 10)}</div>
                  </div>
                  <button className="btn btn-secondary" style={{ fontSize: 12, padding: '4px 8px' }} onClick={() => handleRollback(v.id)}>
                    <RotateCcw size={12} /> Restore
                  </button>
                </div>
              ))}
            </div>
          ) : <p style={{ color: 'var(--muted)' }}>Select a dataset to view snapshots.</p>}
        </div>

        <form className="card" onSubmit={handlePublish} style={{ display: 'grid', gap: 10 }}>
          <h3 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}><Server size={18} /> Publish to Analytical Warehouse</h3>
          <input className="input" placeholder="Warehouse table name" value={tableName} onChange={(e) => setTableName(e.target.value)} required />
          <select className="input" value={modelType} onChange={(e) => setModelType(e.target.value)}>
            <option value="fact">Fact Table (Star Schema)</option>
            <option value="dimension">Dimension Table</option>
            <option value="mart">Gold Data Mart</option>
          </select>
          <button className="btn btn-primary" type="submit" disabled={!selectedId}><Layers size={14} /> Publish Parquet to DuckDB Warehouse</button>
          <div style={{ fontSize: 12, color: 'var(--muted)' }}>
            Published Tables ({whTables.length}): {whTables.map((t) => `${t.table_name} (${t.model_type})`).join(', ') || 'None'}
          </div>
        </form>
      </div>

      <div className="card" style={{ display: 'grid', gap: 12 }}>
        <h3 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}><Terminal size={18} /> DuckDB Analytical SQL Query Workspace (Read-Only SELECT)</h3>
        <form onSubmit={handleRunSql} style={{ display: 'grid', gap: 10 }}>
          <textarea className="input" rows={3} value={sql} onChange={(e) => setSql(e.target.value)} style={{ fontFamily: 'monospace' }} />
          <div><button className="btn btn-primary" type="submit"><Play size={14} /> Execute SQL</button></div>
        </form>
        {queryResult && (
          <div style={{ overflowX: 'auto' }}>
            <div style={{ fontSize: 12, color: 'var(--muted)', marginBottom: 6 }}>Returned {queryResult.row_count} row(s)</div>
            <table className="table">
              <thead><tr>{queryResult.columns.map((c: string) => <th key={c}>{c}</th>)}</tr></thead>
              <tbody>
                {queryResult.rows.map((r: any, idx: number) => (
                  <tr key={idx}>{queryResult.columns.map((c: string) => <td key={c}>{String(r[c] ?? '')}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
