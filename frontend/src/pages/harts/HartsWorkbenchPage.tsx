import React, { useEffect, useState } from 'react';
import { GitMerge, Play, Plus, Sparkles, Workflow } from 'lucide-react';
import { hartsApi } from '../../services/saasApi';
import { useToast } from '../../components/ui/ToastProvider';
import { HartsAddDatasetButton } from '../../components/harts/HartsAddDatasetModal';

export function HartsWorkbenchPage() {
  const { notify } = useToast();
  const [datasets, setDatasets] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState('');
  const [cleanOps, setCleanOps] = useState<string[]>(['trim_whitespace', 'deduplicate', 'impute_missing', 'normalize_dates']);
  const [cleanResult, setCleanResult] = useState<any>(null);

  const [leftId, setLeftId] = useState('');
  const [rightId, setRightId] = useState('');
  const [joinType, setJoinType] = useState('inner');
  const [joinKey, setJoinKey] = useState('');
  const [outputName, setOutputName] = useState('integrated_analytics');

  const [pipelines, setPipelines] = useState<any[]>([]);
  const [runs, setRuns] = useState<any[]>([]);
  const [pipeName, setPipeName] = useState('Medallion Bronze-to-Warehouse');

  async function load() {
    const [dRes, pRes] = await Promise.all([hartsApi.datasets(), hartsApi.pipelines()]);
    const list = dRes.datasets || [];
    setDatasets(list);
    if (list.length > 0 && !selectedId) {
      setSelectedId(list[0].id);
      setLeftId(list[0].id);
      setRightId(list[1]?.id || list[0].id);
    }
    setPipelines(pRes.pipelines || []);
    setRuns(pRes.runs || []);
  }

  useEffect(() => {
    load();
  }, []);

  function toggleOp(op: string) {
    setCleanOps((prev) => (prev.includes(op) ? prev.filter((o) => o !== op) : [...prev, op]));
  }

  async function handleClean() {
    try {
      const res = await hartsApi.cleanDataset(selectedId, cleanOps, 'silver');
      setCleanResult(res);
      notify(`Cleaned to Silver v${res.version_number}`, 'success');
      load();
    } catch (err: any) {
      notify(err.message || 'Clean failed', 'error');
    }
  }

  async function handleIntegrate(e: React.FormEvent) {
    e.preventDefault();
    try {
      const res = await hartsApi.integrateDatasets({
        left_dataset_id: leftId,
        right_dataset_id: rightId,
        join_type: joinType,
        join_key: joinKey || null,
        output_name: outputName,
      });
      notify(`Integrated dataset '${res.dataset.name}' (${res.dataset.row_count} rows)`, 'success');
      load();
    } catch (err: any) {
      notify(err.message || 'Integration failed', 'error');
    }
  }

  async function handleCreatePipeline(e: React.FormEvent) {
    e.preventDefault();
    try {
      await hartsApi.createPipeline({
        name: pipeName,
        pipeline_type: 'medallion',
        dag_steps: [{ op: 'profile' }, { op: 'quality' }, { op: 'clean', target_layer: 'silver' }, { op: 'security' }, { op: 'warehouse' }],
      });
      notify('Medallion DAG pipeline created', 'success');
      load();
    } catch (err: any) {
      notify(err.message || 'Pipeline creation failed', 'error');
    }
  }

  async function handleRunPipeline(pipeId: string) {
    if (!selectedId) return;
    try {
      const res = await hartsApi.runPipeline(pipeId, selectedId);
      notify(`Pipeline completed in ${res.duration_ms}ms`, 'success');
      load();
    } catch (err: any) {
      notify(err.message || 'Pipeline run failed', 'error');
    }
  }

  return (
    <div style={{ display: 'grid', gap: 20 }}>
      <div className="page-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <div>
          <h1 style={{ margin: 0, fontSize: 24 }}>Cleaning, Integration & Pipeline Studio</h1>
          <p style={{ margin: '4px 0 0', color: 'var(--muted)' }}>
            Promote Bronze data to Silver with before/after audit, join datasets, and build executable ETL/ELT Medallion DAGs.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <select className="input" value={selectedId} onChange={(e) => setSelectedId(e.target.value)}>
            {datasets.length === 0 && <option value="">No datasets</option>}
            {datasets.map((d) => <option key={d.id} value={d.id}>{d.name} ({d.current_layer})</option>)}
          </select>
          <HartsAddDatasetButton compact onAdded={(newId) => { load().then(() => { if (newId) setSelectedId(newId); }); }} />
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: 16 }}>
        <div className="card" style={{ display: 'grid', gap: 12 }}>
          <h3 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}><Sparkles size={18} /> Data Cleaning Workspace (→ Silver)</h3>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
            {['trim_whitespace', 'deduplicate', 'impute_missing', 'drop_missing_rows', 'standardize_text', 'normalize_dates'].map((op) => (
              <label key={op} style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13, cursor: 'pointer' }}>
                <input type="checkbox" checked={cleanOps.includes(op)} onChange={() => toggleOp(op)} /> {op}
              </label>
            ))}
          </div>
          <button className="btn btn-primary" disabled={!selectedId} onClick={handleClean}>Execute Cleaning & Save Silver Version</button>
          {cleanResult && (
            <div style={{ fontSize: 13, padding: 10, borderRadius: 8, background: 'rgba(16,185,129,0.08)' }}>
              <strong>Before:</strong> {cleanResult.before.rows} rows, {cleanResult.before.missing_cells} missing, {cleanResult.before.duplicate_rows} dups<br />
              <strong>After:</strong> {cleanResult.after.rows} rows, {cleanResult.after.missing_cells} missing, {cleanResult.after.duplicate_rows} dups
            </div>
          )}
        </div>

        <form className="card" onSubmit={handleIntegrate} style={{ display: 'grid', gap: 10 }}>
          <h3 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}><GitMerge size={18} /> Multi-Dataset Integration</h3>
          <select className="input" value={leftId} onChange={(e) => setLeftId(e.target.value)}>
            {datasets.map((d) => <option key={d.id} value={d.id}>Left: {d.name}</option>)}
          </select>
          <select className="input" value={rightId} onChange={(e) => setRightId(e.target.value)}>
            {datasets.map((d) => <option key={d.id} value={d.id}>Right: {d.name}</option>)}
          </select>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
            <select className="input" value={joinType} onChange={(e) => setJoinType(e.target.value)}>
              <option value="inner">INNER JOIN</option>
              <option value="left">LEFT JOIN</option>
              <option value="right">RIGHT JOIN</option>
              <option value="outer">FULL OUTER JOIN</option>
              <option value="union">UNION</option>
            </select>
            <input className="input" placeholder="Join key (auto-suggest if blank)" value={joinKey} onChange={(e) => setJoinKey(e.target.value)} />
          </div>
          <input className="input" placeholder="Output dataset name" value={outputName} onChange={(e) => setOutputName(e.target.value)} required />
          <button className="btn btn-primary" type="submit" disabled={datasets.length < 1}>Integrate Datasets</button>
        </form>
      </div>

      <div className="card" style={{ display: 'grid', gap: 12 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
          <h3 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}><Workflow size={18} /> Executable Medallion ETL/ELT Pipelines</h3>
          <form onSubmit={handleCreatePipeline} style={{ display: 'flex', gap: 8 }}>
            <input className="input" value={pipeName} onChange={(e) => setPipeName(e.target.value)} required />
            <button className="btn btn-secondary" type="submit"><Plus size={14} /> New DAG</button>
          </form>
        </div>
        {pipelines.map((p) => (
          <div key={p.id} style={{ padding: 10, border: '1px solid var(--border)', borderRadius: 8, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
            <div>
              <strong>{p.name}</strong> <span className="badge">{p.pipeline_type}</span>{' '}
              <span style={{ fontSize: 12, color: 'var(--muted)' }}>Steps: {p.dag_steps.map((s: any) => s.op).join(' → ')}</span>
            </div>
            <button className="btn btn-primary" disabled={!selectedId} onClick={() => handleRunPipeline(p.id)}>
              <Play size={14} /> Run on Selected Dataset
            </button>
          </div>
        ))}
        {runs.length > 0 && (
          <div style={{ fontSize: 12, color: 'var(--muted)' }}>
            Latest Run: {runs[0].status} · {runs[0].records_processed} rows · {runs[0].duration_ms}ms · ${runs[0].estimated_cost_usd}
          </div>
        )}
      </div>
    </div>
  );
}
