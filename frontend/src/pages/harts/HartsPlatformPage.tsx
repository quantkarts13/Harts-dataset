import React, { useEffect, useState } from 'react';
import {
  Activity,
  CheckCircle2,
  Cpu,
  FileCheck2,
  GitCommitHorizontal,
  GitCompareArrows,
  Play,
  RotateCcw,
  ShieldAlert,
  Workflow,
  XCircle,
} from 'lucide-react';
import { hartsApi, hartsPlatformApi } from '../../services/saasApi';
import { useToast } from '../../components/ui/ToastProvider';
import { HartsAddDatasetButton } from '../../components/harts/HartsAddDatasetModal';
import { HartsConverterPanel } from '../../components/harts/HartsConverterPanel';

type TabId = 'changes' | 'contracts' | 'staging' | 'approvals' | 'dags' | 'converter' | 'runtime';

export function HartsPlatformPage() {
  const { notify } = useToast();
  const [tab, setTab] = useState<TabId>('changes');
  const [datasets, setDatasets] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState('');

  const [pkInput, setPkInput] = useState('id');
  const [watermarkCol, setWatermarkCol] = useState('');
  const [manifests, setManifests] = useState<any[]>([]);

  const [contractName, setContractName] = useState('core_business_contract');
  const [contractCol, setContractCol] = useState('');
  const [contractRuleType, setContractRuleType] = useState('required');
  const [contractMin, setContractMin] = useState('0');
  const [contractThreshold, setContractThreshold] = useState('15');
  const [contracts, setContracts] = useState<any[]>([]);

  const [batches, setBatches] = useState<any[]>([]);
  const [commits, setCommits] = useState<any[]>([]);
  const [rejected, setRejected] = useState<any[]>([]);
  const [selectedContractId, setSelectedContractId] = useState('');

  const [recs, setRecs] = useState<any>(null);
  const [approvals, setApprovals] = useState<any[]>([]);

  const [dagRuns, setDagRuns] = useState<any[]>([]);
  const [dagName, setDagName] = useState('medallion_incremental_dag');

  const [caps, setCaps] = useState<any>(null);

  async function loadAll(dsId = selectedId) {
    try {
      const [dRes, mRes, cRes, bRes, cmRes, rRes, aRes, dagRes, capRes] = await Promise.all([
        hartsApi.datasets(),
        hartsPlatformApi.changeManifests(dsId),
        hartsPlatformApi.contracts(dsId),
        hartsPlatformApi.stagingBatches(),
        hartsPlatformApi.commits(),
        hartsPlatformApi.rejectedRecords(dsId),
        hartsPlatformApi.approvals(),
        hartsPlatformApi.dagRuns(),
        hartsPlatformApi.capabilities(),
      ]);
      const list = dRes.datasets || [];
      setDatasets(list);
      if (!dsId && list.length > 0) setSelectedId(list[0].id);
      setManifests(mRes.manifests || []);
      setContracts(cRes.contracts || []);
      setBatches(bRes.batches || []);
      setCommits(cmRes.commits || []);
      setRejected(rRes.records || []);
      setApprovals(aRes.approvals || []);
      setDagRuns(dagRes.runs || []);
      setCaps(capRes);
    } catch (err: any) {
      notify(err.message || 'Failed to load platform data', 'error');
    }
  }

  useEffect(() => {
    loadAll();
  }, []);

  useEffect(() => {
    if (selectedId) loadAll(selectedId);
  }, [selectedId]);

  async function handleRunManifest(e: React.FormEvent) {
    e.preventDefault();
    const pks = pkInput.split(',').map((s) => s.trim()).filter(Boolean);
    try {
      const res = await hartsPlatformApi.runChangeManifest({
        dataset_id: selectedId,
        primary_keys: pks,
        watermark_column: watermarkCol || null,
      });
      notify(`Manifest created: +${res.inserted_count} / ~${res.updated_count} / -${res.deleted_count} / =${res.unchanged_count}`, 'success');
      loadAll(selectedId);
    } catch (err: any) {
      notify(err.message || 'Change manifest failed', 'error');
    }
  }

  async function handleCreateContract(e: React.FormEvent) {
    e.preventDefault();
    const col = contractCol.trim();
    const rule: any = { type: contractRuleType, column: col, name: `${contractRuleType}:${col}` };
    if (contractRuleType === 'numeric_range') rule.min = Number(contractMin);
    if (contractRuleType === 'variation_threshold') rule.threshold_pct = Number(contractThreshold);
    try {
      await hartsPlatformApi.createContract({
        dataset_id: selectedId,
        name: contractName,
        primary_key_columns: pkInput.split(',').map((s) => s.trim()).filter(Boolean),
        rules: [rule],
      });
      notify('Versioned business contract saved', 'success');
      loadAll(selectedId);
    } catch (err: any) {
      notify(err.message || 'Contract creation failed', 'error');
    }
  }

  async function handleStage() {
    try {
      const res = await hartsPlatformApi.stageBatch({
        dataset_id: selectedId,
        contract_id: selectedContractId || null,
      });
      notify(`Staged batch: ${res.valid_row_count} valid, ${res.rejected_row_count} rejected`, 'success');
      loadAll(selectedId);
    } catch (err: any) {
      notify(err.message || 'Staging failed', 'error');
    }
  }

  async function handleMerge(batchId: string) {
    try {
      const res = await hartsPlatformApi.mergeBatch(batchId, 'silver');
      notify(`Committed ${res.rows_merged} row(s) (acid_guarantees=${String(res.acid_guarantees)})`, 'success');
      loadAll(selectedId);
    } catch (err: any) {
      notify(err.message || 'Merge failed', 'error');
    }
  }

  async function handleRunDag() {
    const pks = pkInput.split(',').map((s) => s.trim()).filter(Boolean);
    const nodes: any[] = [
      { id: 'profile', op: 'profile', depends_on: [] },
      { id: 'quality', op: 'quality', depends_on: ['profile'] },
      ...(pks.length > 0 ? [{ id: 'changes', op: 'change_manifest', depends_on: ['profile'], params: { primary_keys: pks } }] : []),
      { id: 'stage', op: 'stage', depends_on: ['quality'], params: { contract_id: selectedContractId || null } },
    ];
    try {
      const res = await hartsPlatformApi.executeDag({
        pipeline_name: dagName,
        dataset_id: selectedId,
        nodes,
        max_retries: 2,
      });
      notify(`DAG '${res.pipeline_name}' finished with status: ${res.status}`, res.status === 'completed' ? 'success' : 'error');
      loadAll(selectedId);
    } catch (err: any) {
      notify(err.message || 'DAG execution failed', 'error');
    }
  }

  async function handleGetRecs() {
    try {
      const res = await hartsPlatformApi.recommendations(selectedId);
      setRecs(res);
    } catch (err: any) {
      notify(err.message || 'Recommendation fetch failed', 'error');
    }
  }

  async function handleRequestApproval(rec: any) {
    try {
      const res = await hartsPlatformApi.createApproval({
        dataset_id: selectedId,
        action_type: rec.action_type,
        rationale: rec.explanation,
        plan: rec.plan,
      });
      notify(`Approval created (${res.risk_level}) · hash ${res.plan_hash.slice(0, 10)}`, 'success');
      loadAll(selectedId);
    } catch (err: any) {
      notify(err.message || 'Approval creation failed', 'error');
    }
  }

  return (
    <div style={{ display: 'grid', gap: 20 }}>
      <div className="page-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <div>
          <h1 style={{ margin: 0, fontSize: 24 }}>Harts Platform Control Plane</h1>
          <p style={{ margin: '4px 0 0', color: 'var(--muted)' }}>
            "AI recommends. Deterministic engines execute. Humans govern."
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

      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        {([
          ['changes', 'Change Intelligence', GitCompareArrows],
          ['contracts', 'Business Contracts', FileCheck2],
          ['staging', 'Staging, Merge & Rejects', GitCommitHorizontal],
          ['approvals', 'AI & Approval Center', ShieldAlert],
          ['dags', 'DAG Execution Monitor', Workflow],
          ['converter', 'DB Converter & ER Studio', GitCommitHorizontal],
          ['runtime', 'Runtime & Adapters', Cpu],
        ] as const).map(([id, label, Icon]) => (
          <button key={id} className={`btn ${tab === id ? 'btn-primary' : 'btn-secondary'}`} onClick={() => setTab(id)}>
            <Icon size={14} /> {label}
          </button>
        ))}
      </div>

      {tab === 'changes' && (
        <div style={{ display: 'grid', gap: 16 }}>
          <form className="card" onSubmit={handleRunManifest} style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
            <input className="input" placeholder="Primary key col(s), comma-separated" value={pkInput} onChange={(e) => setPkInput(e.target.value)} required />
            <input className="input" placeholder="Watermark column (optional)" value={watermarkCol} onChange={(e) => setWatermarkCol(e.target.value)} />
            <button className="btn btn-primary" type="submit" disabled={!selectedId}><Play size={14} /> Compute Change Manifest</button>
          </form>
          <div className="card">
            <h3 style={{ marginTop: 0 }}>Change Manifests ({manifests.length})</h3>
            <div style={{ overflowX: 'auto' }}>
              <table className="table">
                <thead><tr><th>Inserted</th><th>Updated</th><th>Deleted</th><th>Unchanged</th><th>Dup Keys</th><th>Schema Drift</th><th>Watermark</th></tr></thead>
                <tbody>
                  {manifests.map((m) => (
                    <tr key={m.id}>
                      <td>+{m.inserted_count}</td>
                      <td>~{m.updated_count}</td>
                      <td>-{m.deleted_count}</td>
                      <td>={m.unchanged_count}</td>
                      <td>{m.duplicate_key_count}</td>
                      <td>{m.schema_changes?.has_drift ? 'Yes' : 'No'}</td>
                      <td>{m.watermark_value || '-'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {tab === 'contracts' && (
        <div style={{ display: 'grid', gap: 16 }}>
          <form className="card" onSubmit={handleCreateContract} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 10 }}>
            <input className="input" placeholder="Contract name" value={contractName} onChange={(e) => setContractName(e.target.value)} required />
            <input className="input" placeholder="Column name" value={contractCol} onChange={(e) => setContractCol(e.target.value)} required />
            <select className="input" value={contractRuleType} onChange={(e) => setContractRuleType(e.target.value)}>
              <option value="required">required</option>
              <option value="unique">unique</option>
              <option value="numeric_range">numeric_range</option>
              <option value="variation_threshold">variation_threshold (%)</option>
            </select>
            {contractRuleType === 'numeric_range' && <input className="input" type="number" placeholder="Min" value={contractMin} onChange={(e) => setContractMin(e.target.value)} />}
            {contractRuleType === 'variation_threshold' && <input className="input" type="number" placeholder="Threshold %" value={contractThreshold} onChange={(e) => setContractThreshold(e.target.value)} />}
            <button className="btn btn-primary" type="submit" disabled={!selectedId}>Create Contract Version</button>
          </form>
          <div className="card">
            <h3 style={{ marginTop: 0 }}>Versioned Business Contracts ({contracts.length})</h3>
            {contracts.map((c) => (
              <div key={c.id} style={{ padding: 10, border: '1px solid var(--border)', borderRadius: 8, marginBottom: 8, fontSize: 13 }}>
                <strong>{c.name}</strong> <span className="badge">v{c.version}</span> · PK: {(c.primary_key_columns || []).join(', ') || 'none'} · Rules: {(c.rules || []).map((r: any) => r.name || r.type).join(', ')}
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === 'staging' && (
        <div style={{ display: 'grid', gap: 16 }}>
          <div className="card" style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
            <select className="input" value={selectedContractId} onChange={(e) => setSelectedContractId(e.target.value)}>
              <option value="">No contract (pass-through stage)</option>
              {contracts.map((c) => <option key={c.id} value={c.id}>{c.name} (v{c.version})</option>)}
            </select>
            <button className="btn btn-primary" disabled={!selectedId} onClick={handleStage}><Play size={14} /> Stage & Validate Batch</button>
          </div>
          <div className="card">
            <h3 style={{ marginTop: 0 }}>Staging Batches ({batches.length})</h3>
            {batches.map((b) => (
              <div key={b.id} style={{ padding: 10, border: '1px solid var(--border)', borderRadius: 8, marginBottom: 8, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                <div style={{ fontSize: 13 }}>
                  <strong>{b.id.slice(0, 8)}</strong> <span className="badge">{b.status}</span> · Valid: {b.valid_row_count} · Rejected: {b.rejected_row_count}
                  {b.warnings?.length > 0 && <div style={{ color: '#f59e0b', fontSize: 12 }}>{b.warnings[0].message}</div>}
                </div>
                {b.status !== 'committed' && <button className="btn btn-primary" onClick={() => handleMerge(b.id)}>Merge & Commit to Silver</button>}
              </div>
            ))}
          </div>
          <div className="card">
            <h3 style={{ marginTop: 0 }}>Commit Ledger ({commits.length})</h3>
            {commits.map((c) => (
              <div key={c.id} style={{ padding: 10, border: '1px solid var(--border)', borderRadius: 8, marginBottom: 8, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, fontSize: 13 }}>
                <div>
                  <strong>{c.storage_format}</strong> · ACID: <strong>{String(c.acid_guarantees)}</strong> · Merged: {c.rows_merged} · Rejected: {c.rows_rejected} <span className="badge">{c.status}</span>
                </div>
                {c.status === 'committed' && c.previous_version_id && (
                  <button className="btn btn-secondary" onClick={() => hartsPlatformApi.rollbackCommit(c.id).then(() => loadAll(selectedId))}><RotateCcw size={13} /> Rollback</button>
                )}
              </div>
            ))}
          </div>
          <div className="card">
            <h3 style={{ marginTop: 0 }}>Rejected Records Quarantine ({rejected.length})</h3>
            {rejected.map((r) => (
              <div key={r.id} style={{ padding: 8, border: '1px solid var(--border)', borderRadius: 8, marginBottom: 6, fontSize: 12, display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                <span><strong>{r.record_identifier}</strong> [{r.failed_rule}] — {r.rejection_reason} ({r.resolution_status})</span>
                {r.resolution_status === 'quarantined' && (
                  <button className="btn btn-secondary" style={{ fontSize: 11, padding: '2px 8px' }} onClick={() => hartsPlatformApi.resolveRejected(r.id, { action: 'dismiss' }).then(() => loadAll(selectedId))}>Dismiss</button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === 'approvals' && (
        <div style={{ display: 'grid', gap: 16 }}>
          <div className="card">
            <button className="btn btn-primary" disabled={!selectedId} onClick={handleGetRecs}><Activity size={14} /> Generate Grounded AI Recommendations</button>
            {recs?.recommendations?.map((rec: any, idx: number) => (
              <div key={idx} style={{ padding: 10, border: '1px solid var(--border)', borderRadius: 8, marginTop: 10, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                <div style={{ fontSize: 13 }}>
                  <strong>{rec.action_type}</strong> <span className="badge">{rec.risk_level}</span> — {rec.explanation}
                </div>
                <button className="btn btn-secondary" onClick={() => handleRequestApproval(rec)}>Submit Plan for Approval</button>
              </div>
            ))}
          </div>
          <div className="card">
            <h3 style={{ marginTop: 0 }}>Immutable Plan-Bound Approvals ({approvals.length})</h3>
            {approvals.map((a) => (
              <div key={a.id} style={{ padding: 10, border: '1px solid var(--border)', borderRadius: 8, marginBottom: 8, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, fontSize: 13 }}>
                <div>
                  <strong>{a.action_type}</strong> <span className="badge">{a.risk_level}</span> <span className="badge">{a.status}</span> · hash:{a.plan_hash.slice(0, 10)}
                  <div style={{ fontSize: 12, color: 'var(--muted)' }}>{a.decision_note || a.rationale}</div>
                </div>
                <div style={{ display: 'flex', gap: 6 }}>
                  {a.status === 'pending' && (
                    <>
                      <button className="btn btn-primary" onClick={() => hartsPlatformApi.decideApproval(a.id, 'approved').then(() => loadAll(selectedId))}><CheckCircle2 size={13} /> Approve</button>
                      <button className="btn btn-secondary" onClick={() => hartsPlatformApi.decideApproval(a.id, 'rejected').then(() => loadAll(selectedId))}><XCircle size={13} /> Reject</button>
                    </>
                  )}
                  {a.status === 'approved' && (
                    <button className="btn btn-primary" onClick={() => hartsPlatformApi.executeApproval(a.id).then(() => loadAll(selectedId)).catch((e: any) => notify(e.message, 'error'))}><Play size={13} /> Execute Approved Plan</button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === 'dags' && (
        <div style={{ display: 'grid', gap: 16 }}>
          <div className="card" style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
            <input className="input" value={dagName} onChange={(e) => setDagName(e.target.value)} />
            <button className="btn btn-primary" disabled={!selectedId} onClick={handleRunDag}><Play size={14} /> Execute Validated DAG</button>
          </div>
          <div className="card">
            <h3 style={{ marginTop: 0 }}>DAG Execution History ({dagRuns.length})</h3>
            {dagRuns.map((r) => (
              <div key={r.id} style={{ padding: 10, border: '1px solid var(--border)', borderRadius: 8, marginBottom: 8, fontSize: 13 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span><strong>{r.pipeline_name}</strong> (v{r.dag_version}) · <span className="badge">{r.status}</span> · engine: {r.engine_name}</span>
                  {(r.status === 'running' || r.status === 'pending') && (
                    <button className="btn btn-secondary" onClick={() => hartsPlatformApi.cancelDag(r.id).then(() => loadAll(selectedId))}>Cancel</button>
                  )}
                </div>
                <div style={{ fontSize: 12, color: 'var(--muted)', marginTop: 4 }}>
                  Order: {(r.execution_order || []).join(' → ')} | Checkpoints: {Object.keys(r.checkpoints || {}).join(', ') || 'none'}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === 'converter' && <HartsConverterPanel datasetId={selectedId} />}

      {tab === 'runtime' && caps && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Runtime & Adapter Capabilities (Live-Probed)</h3>
          <p style={{ fontSize: 13, color: 'var(--muted)' }}>Active Mode: <strong>{caps.mode}</strong> · Checked: {caps.checked_at}</p>
          <pre style={{ background: 'rgba(15,23,42,0.06)', padding: 12, borderRadius: 8, overflowX: 'auto', fontSize: 12 }}>
            {JSON.stringify(caps, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
}
