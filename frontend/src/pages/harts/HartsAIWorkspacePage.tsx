import React, { useEffect, useState } from 'react';
import { Bot, CheckCircle2, Play, ShieldCheck } from 'lucide-react';
import { hartsApi } from '../../services/saasApi';
import { useToast } from '../../components/ui/ToastProvider';
import { HartsAddDatasetButton } from '../../components/harts/HartsAddDatasetModal';

export function HartsAIWorkspacePage() {
  const { notify } = useToast();
  const [agents, setAgents] = useState<any[]>([]);
  const [datasets, setDatasets] = useState<any[]>([]);
  const [selectedDs, setSelectedDs] = useState<string[]>([]);
  const [instruction, setInstruction] = useState(
    'Analyze our dataset, identify data quality issues, detect suspicious records, clean the data to Silver, and prepare a Gold warehouse table.'
  );
  const [autoApprove, setAutoApprove] = useState(false);
  const [runs, setRuns] = useState<any[]>([]);
  const [running, setRunning] = useState(false);

  async function load() {
    const [aRes, dRes, rRes] = await Promise.all([
      hartsApi.agentCatalog(),
      hartsApi.datasets(),
      hartsApi.orchestrateRuns(),
    ]);
    setAgents(aRes.agents || []);
    setDatasets(dRes.datasets || []);
    setRuns(rRes.runs || []);
  }

  useEffect(() => {
    load();
  }, []);

  function toggleDataset(id: string) {
    setSelectedDs((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }

  async function handleRun(e: React.FormEvent) {
    e.preventDefault();
    setRunning(true);
    try {
      const res = await hartsApi.orchestrate({ instruction, dataset_ids: selectedDs, auto_approve: autoApprove });
      notify(`Orchestrator run status: ${res.status}`, 'success');
      load();
    } catch (err: any) {
      notify(err.message || 'Orchestration failed', 'error');
    } finally {
      setRunning(false);
    }
  }

  async function handleApprove(runId: string) {
    try {
      const res = await hartsApi.approveOrchestrateRun(runId);
      notify(`Approved & executed: ${res.status}`, 'success');
      load();
    } catch (err: any) {
      notify(err.message || 'Approval execution failed', 'error');
    }
  }

  return (
    <div style={{ display: 'grid', gap: 20 }}>
      <div className="page-header">
        <h1 style={{ margin: 0, fontSize: 24 }}>Harts 21-Agent Central Orchestrator Workspace</h1>
        <p style={{ margin: '4px 0 0', color: 'var(--muted)' }}>
          Describe your data engineering goal in natural language. The Central Orchestrator builds a plan, delegates to 21 specialized agents, enforces approvals, and audits results.
        </p>
      </div>

      <form className="card" onSubmit={handleRun} style={{ display: 'grid', gap: 12 }}>
        <textarea className="input" rows={3} value={instruction} onChange={(e) => setInstruction(e.target.value)} required />
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
          {datasets.map((d) => (
            <label key={d.id} style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
              <input type="checkbox" checked={selectedDs.includes(d.id)} onChange={() => toggleDataset(d.id)} />
              {d.name} ({d.current_layer})
            </label>
          ))}
          <HartsAddDatasetButton
            compact
            label="Add Dataset / DB / Folder"
            onAdded={(newId) => {
              load().then(() => {
                if (newId) setSelectedDs((prev) => (prev.includes(newId) ? prev : [...prev, newId]));
              });
            }}
          />
        </div>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
          <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
            <input type="checkbox" checked={autoApprove} onChange={(e) => setAutoApprove(e.target.checked)} />
            Auto-approve mutating cleaning/join operations
          </label>
          <button className="btn btn-primary" type="submit" disabled={running}>
            <Play size={14} /> {running ? 'Orchestrating...' : 'Launch Multi-Agent Workflow'}
          </button>
        </div>
      </form>

      <div className="card">
        <h3 style={{ marginTop: 0, display: 'flex', alignItems: 'center', gap: 8 }}><Bot size={18} /> Orchestration Runs & Execution Plans ({runs.length})</h3>
        {runs.map((r) => (
          <div key={r.id} style={{ padding: 12, border: '1px solid var(--border)', borderRadius: 8, marginBottom: 12, display: 'grid', gap: 8 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
              <div>
                <strong>{r.instruction}</strong> <span className="badge">{r.status}</span>
              </div>
              {r.status === 'awaiting_approval' && (
                <button className="btn btn-primary" onClick={() => handleApprove(r.id)}>
                  <CheckCircle2 size={14} /> Approve & Execute Plan
                </button>
              )}
            </div>
            <div style={{ fontSize: 12, color: 'var(--muted)' }}>
              Agents Assigned: {(r.agent_assignments || []).join(', ')}
            </div>
            {r.agent_logs?.length > 0 && (
              <div style={{ display: 'grid', gap: 4, fontSize: 12 }}>
                {r.agent_logs.map((l: any, idx: number) => (
                  <div key={idx}>• <strong>{l.agent}</strong> [{l.status}]: {l.summary || l.message || l.error}</div>
                ))}
              </div>
            )}
            {r.governance_eval?.auditor && (
              <div style={{ fontSize: 12, color: '#10b981', display: 'flex', alignItems: 'center', gap: 6 }}>
                <ShieldCheck size={14} /> AI Governance Audit: policy_compliant={String(r.governance_eval.policy_compliant)} · steps_audited={r.governance_eval.steps_audited}
              </div>
            )}
          </div>
        ))}
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>21 Coordinated Specialized Agents</h3>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))', gap: 10 }}>
          {agents.map((a) => (
            <div key={a.id} style={{ padding: 10, border: '1px solid var(--border)', borderRadius: 8 }}>
              <div style={{ fontWeight: 600, fontSize: 13 }}>{a.name}</div>
              <div style={{ fontSize: 12, color: 'var(--muted)' }}>{a.role}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
