import React, { useEffect, useState } from 'react';
import { BookOpen, GitBranch, Plus, Shield } from 'lucide-react';
import { hartsApi } from '../../services/saasApi';
import { useToast } from '../../components/ui/ToastProvider';
import { HartsAddDatasetButton } from '../../components/harts/HartsAddDatasetModal';

export function HartsGovernancePage() {
  const { notify } = useToast();
  const [datasets, setDatasets] = useState<any[]>([]);
  const [lineage, setLineage] = useState<any[]>([]);
  const [policies, setPolicies] = useState<any[]>([]);
  const [policyName, setPolicyName] = useState('');
  const [policyType, setPolicyType] = useState('retention');

  async function load() {
    const [dRes, lRes, pRes] = await Promise.all([hartsApi.datasets(), hartsApi.lineage(), hartsApi.policies()]);
    setDatasets(dRes.datasets || []);
    setLineage(lRes.edges || []);
    setPolicies(pRes.policies || []);
  }

  useEffect(() => {
    load();
  }, []);

  async function handleCreatePolicy(e: React.FormEvent) {
    e.preventDefault();
    try {
      await hartsApi.createPolicy({ name: policyName, policy_type: policyType, rules: { retention_days: 365 } });
      notify('Governance policy created', 'success');
      setPolicyName('');
      load();
    } catch (err: any) {
      notify(err.message || 'Policy creation failed', 'error');
    }
  }

  return (
    <div style={{ display: 'grid', gap: 20 }}>
      <div className="page-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <div>
          <h1 style={{ margin: 0, fontSize: 24 }}>Data Catalog, Lineage & Governance Center</h1>
          <p style={{ margin: '4px 0 0', color: 'var(--muted)' }}>
            Enterprise data catalog classifications, immutable end-to-end lineage graph, and lifecycle retention policies.
          </p>
        </div>
        <HartsAddDatasetButton compact onAdded={() => load()} />
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0, display: 'flex', alignItems: 'center', gap: 8 }}><BookOpen size={18} /> Enterprise Data Catalog ({datasets.length})</h3>
        <table className="table">
          <thead><tr><th>Dataset</th><th>Layer</th><th>Rows</th><th>Quality</th><th>Classification</th><th>PII</th><th>Retention</th></tr></thead>
          <tbody>
            {datasets.map((d) => (
              <tr key={d.id}>
                <td><strong>{d.name}</strong></td>
                <td><span className="badge">{d.current_layer}</span></td>
                <td>{d.row_count}</td>
                <td>{d.quality_score ?? 'N/A'}</td>
                <td>{d.classification}</td>
                <td>{d.pii_detected ? 'Yes' : 'No'}</td>
                <td>{d.retention_days}d</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: 16 }}>
        <div className="card">
          <h3 style={{ marginTop: 0, display: 'flex', alignItems: 'center', gap: 8 }}><GitBranch size={18} /> Data Lineage Edges ({lineage.length})</h3>
          <div style={{ display: 'grid', gap: 8, maxHeight: 240, overflowY: 'auto' }}>
            {lineage.map((e) => (
              <div key={e.id} style={{ padding: 8, border: '1px solid var(--border)', borderRadius: 8, fontSize: 12 }}>
                <strong>{e.operation}</strong>: {e.source_dataset_id ? e.source_dataset_id.slice(0, 8) : 'raw_source'} → {e.target_dataset_id.slice(0, 8)}
              </div>
            ))}
          </div>
        </div>

        <div className="card" style={{ display: 'grid', gap: 10 }}>
          <h3 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}><Shield size={18} /> Governance Policies ({policies.length})</h3>
          <form onSubmit={handleCreatePolicy} style={{ display: 'flex', gap: 8 }}>
            <input className="input" placeholder="Policy name" value={policyName} onChange={(e) => setPolicyName(e.target.value)} required />
            <select className="input" value={policyType} onChange={(e) => setPolicyType(e.target.value)}>
              <option value="retention">Retention</option>
              <option value="pii_masking">PII Masking</option>
              <option value="data_contract">Data Contract</option>
            </select>
            <button className="btn btn-primary" type="submit"><Plus size={14} /></button>
          </form>
          {policies.map((p) => (
            <div key={p.id} style={{ padding: 8, border: '1px solid var(--border)', borderRadius: 8, fontSize: 13 }}>
              <strong>{p.name}</strong> <span className="badge">{p.policy_type}</span> · {p.status}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
