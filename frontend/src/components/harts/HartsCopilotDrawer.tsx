import React, { useEffect, useState } from 'react';
import { Bot, CheckCircle2, Edit3, RotateCcw, Send, ShieldAlert, Sparkles, X, XCircle } from 'lucide-react';
import { hartsApi, hartsCopilotApi } from '../../services/saasApi';
import { useToast } from '../ui/ToastProvider';

const QUICK_PROMPTS = [
  'Suggest PK/FK schema',
  'Explain quality failures',
  'Draft business contract',
  'Write read-only DuckDB SQL',
  'Propose safe cleaning plan',
];

export function HartsCopilotDrawer() {
  const { notify } = useToast();
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<any>(null);
  const [datasets, setDatasets] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState('');
  const [schemaOnly, setSchemaOnly] = useState(true);
  const [prompt, setPrompt] = useState('');
  const [history, setHistory] = useState<any[]>([]);
  const [busy, setBusy] = useState(false);
  const [editingPlanId, setEditingPlanId] = useState<string | null>(null);
  const [editedJson, setEditedJson] = useState('');

  async function refresh() {
    try {
      const [st, ds, hist] = await Promise.all([
        hartsCopilotApi.status(),
        hartsApi.datasets(),
        hartsCopilotApi.history(),
      ]);
      setStatus(st);
      const list = ds.datasets || [];
      setDatasets(list);
      if (!selectedId && list.length > 0) setSelectedId(list[0].id);
      setHistory(hist.plans || []);
    } catch {
      // Quietly ignore if user isn't on an active org yet
    }
  }

  useEffect(() => {
    if (open) refresh();
  }, [open]);

  async function handleSuggest(textOverride?: string) {
    const q = (textOverride ?? prompt).trim();
    if (!selectedId || !q) {
      notify('Select a dataset and enter a request.', 'error');
      return;
    }
    setBusy(true);
    try {
      await hartsCopilotApi.suggest({
        dataset_id: selectedId,
        prompt: q,
        schema_only: schemaOnly,
        mode_override: schemaOnly ? 'auto' : 'ollama',
      });
      setPrompt('');
      await refresh();
    } catch (err: any) {
      notify(err.message || 'Copilot suggestion failed', 'error');
    } finally {
      setBusy(false);
    }
  }

  async function handleAccept(plan: any, useEdited = false) {
    setBusy(true);
    try {
      let editedPayload: any = undefined;
      if (useEdited) {
        editedPayload = JSON.parse(editedJson);
      }
      const res = await hartsCopilotApi.accept(plan.plan_id, { edited_payload: editedPayload });
      notify(`Plan ${res.status} via ${res.action_type}`, res.status === 'executed' ? 'success' : 'error');
      setEditingPlanId(null);
      await refresh();
    } catch (err: any) {
      notify(err.message || 'Accept failed', 'error');
    } finally {
      setBusy(false);
    }
  }

  async function handleReject(planId: string) {
    try {
      await hartsCopilotApi.reject(planId, 'Rejected from Copilot drawer');
      notify('Plan rejected (zero side effects)', 'info');
      await refresh();
    } catch (err: any) {
      notify(err.message || 'Reject failed', 'error');
    }
  }

  async function handleRollback(planId: string) {
    try {
      const res = await hartsCopilotApi.rollback(planId);
      notify(`Rolled back to ${res.restored_layer}`, 'success');
      await refresh();
    } catch (err: any) {
      notify(err.message || 'Rollback failed', 'error');
    }
  }

  const providerBadge = status?.gemini?.ready
    ? `Gemini (${status.gemini.model})`
    : status?.ollama?.reachable
    ? `Ollama (${status.ollama.configured_model})`
    : 'Deterministic Fallback';

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="btn btn-primary"
        title="Open Harts Copilot"
        style={{
          position: 'fixed',
          right: 22,
          bottom: 22,
          zIndex: 900,
          boxShadow: '0 8px 24px rgba(99,102,241,0.35)',
          borderRadius: 999,
          padding: '10px 18px',
        }}
      >
        <Sparkles size={16} /> Harts Copilot
      </button>

      {open && (
        <aside
          style={{
            position: 'fixed',
            top: 0,
            right: 0,
            bottom: 0,
            width: 'min(440px, 100vw)',
            background: '#ffffff',
            borderLeft: '1px solid var(--border, #e2e8f0)',
            boxShadow: '-8px 0 32px rgba(15,23,42,0.14)',
            zIndex: 1000,
            display: 'flex',
            flexDirection: 'column',
            padding: 16,
            gap: 12,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <Bot size={20} color="#6366f1" />
              <div>
                <div style={{ fontWeight: 700, fontSize: 15 }}>Harts Copilot</div>
                <div style={{ fontSize: 11, color: '#64748b' }}>{providerBadge}</div>
              </div>
            </div>
            <button type="button" className="btn btn-secondary" style={{ padding: '4px 8px' }} onClick={() => setOpen(false)}>
              <X size={16} />
            </button>
          </div>

          {status?.ollama?.ram_warnings?.length > 0 && (
            <div className="alert alert-warning" style={{ fontSize: 11, padding: 8 }}>
              {status.ollama.ram_warnings[0]}
            </div>
          )}

          <div style={{ display: 'grid', gap: 8 }}>
            <select className="input" value={selectedId} onChange={(e) => setSelectedId(e.target.value)}>
              {datasets.length === 0 && <option value="">No datasets uploaded</option>}
              {datasets.map((d) => (
                <option key={d.id} value={d.id}>{d.name} ({d.current_layer})</option>
              ))}
            </select>
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12, color: '#475569' }}>
              <input type="checkbox" checked={schemaOnly} onChange={(e) => setSchemaOnly(e.target.checked)} />
              <span><strong>Schema Only (Cloud Safe)</strong> — uncheck for Local-Only Ollama</span>
            </label>
          </div>

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {QUICK_PROMPTS.map((qp) => (
              <button key={qp} type="button" className="btn btn-secondary" style={{ fontSize: 11, padding: '4px 8px' }} disabled={busy || !selectedId} onClick={() => handleSuggest(qp)}>
                {qp}
              </button>
            ))}
          </div>

          <div style={{ flex: 1, overflowY: 'auto', display: 'grid', gap: 10, alignContent: 'start' }}>
            {history.length === 0 && (
              <div style={{ fontSize: 12, color: '#64748b', textAlign: 'center', padding: 20 }}>
                Ask Copilot to propose a cleaning plan, DuckDB query, contract rule, or PK/FK schema. Nothing executes without your permission.
              </div>
            )}
            {history.map((plan) => (
              <div key={plan.plan_id} style={{ border: '1px solid #e2e8f0', borderRadius: 10, padding: 10, fontSize: 12, display: 'grid', gap: 6 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                  <strong>{plan.action_type}</strong>
                  <div style={{ display: 'flex', gap: 4 }}>
                    <span className="badge">{plan.risk_level}</span>
                    <span className="badge">{plan.status}</span>
                  </div>
                </div>
                <div>{plan.summary}</div>
                <div style={{ fontSize: 11, color: '#64748b' }}>
                  Provider: <strong>{plan.provider_used}</strong> ({plan.model_used}) · {plan.privacy_scope}
                  {plan.fallback_reason ? ` · fallback: ${plan.fallback_reason}` : ''}
                </div>
                {(plan.risk_level === 'MEDIUM' || plan.risk_level === 'HIGH') && plan.status === 'proposed' && (
                  <div style={{ background: '#fef3c7', color: '#92400e', padding: 6, borderRadius: 6, fontSize: 11, display: 'flex', gap: 6, alignItems: 'center' }}>
                    <ShieldAlert size={13} />
                    <span>Permission required · hash: {plan.plan_hash.slice(0, 10)}</span>
                  </div>
                )}
                {editingPlanId === plan.plan_id ? (
                  <div style={{ display: 'grid', gap: 6 }}>
                    <textarea className="input" rows={4} style={{ fontFamily: 'monospace', fontSize: 11 }} value={editedJson} onChange={(e) => setEditedJson(e.target.value)} />
                    <div style={{ display: 'flex', gap: 6 }}>
                      <button type="button" className="btn btn-primary" style={{ fontSize: 11, padding: '4px 8px' }} disabled={busy} onClick={() => handleAccept(plan, true)}>Apply Edited</button>
                      <button type="button" className="btn btn-secondary" style={{ fontSize: 11, padding: '4px 8px' }} onClick={() => setEditingPlanId(null)}>Cancel</button>
                    </div>
                  </div>
                ) : (
                  <pre style={{ background: '#f8fafc', padding: 8, borderRadius: 6, overflowX: 'auto', fontSize: 11, margin: 0 }}>
                    {JSON.stringify(plan.diff_preview?.after?.proposed_payload ?? plan.action_payload, null, 2)}
                  </pre>
                )}
                {plan.status === 'proposed' && editingPlanId !== plan.plan_id && (
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    <button type="button" className="btn btn-primary" style={{ fontSize: 11, padding: '4px 8px' }} disabled={busy} onClick={() => handleAccept(plan, false)}>
                      <CheckCircle2 size={12} /> Accept
                    </button>
                    <button type="button" className="btn btn-secondary" style={{ fontSize: 11, padding: '4px 8px' }} onClick={() => { setEditingPlanId(plan.plan_id); setEditedJson(JSON.stringify(plan.action_payload, null, 2)); }}>
                      <Edit3 size={12} /> Edit &amp; Apply
                    </button>
                    <button type="button" className="btn btn-secondary" style={{ fontSize: 11, padding: '4px 8px' }} onClick={() => handleReject(plan.plan_id)}>
                      <XCircle size={12} /> Reject
                    </button>
                  </div>
                )}
                {plan.status === 'executed' && plan.rollback_version_id && (
                  <button type="button" className="btn btn-secondary" style={{ fontSize: 11, padding: '4px 8px', width: 'fit-content' }} onClick={() => handleRollback(plan.plan_id)}>
                    <RotateCcw size={12} /> Rollback
                  </button>
                )}
              </div>
            ))}
          </div>

          <form onSubmit={(e) => { e.preventDefault(); handleSuggest(); }} style={{ display: 'flex', gap: 8 }}>
            <input className="input" style={{ flex: 1 }} placeholder="Ask Copilot to propose an action..." value={prompt} onChange={(e) => setPrompt(e.target.value)} />
            <button type="submit" className="btn btn-primary" disabled={busy || !selectedId || !prompt.trim()}>
              <Send size={14} />
            </button>
          </form>
        </aside>
      )}
    </>
  );
}
