import React, { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { Download, Plus } from 'lucide-react';
import { saasApi } from '../../services/saasApi';
import { StatusBadge } from '../../components/StatusBadge';
import { useToast } from '../../components/ui/ToastProvider';

const TABS = [
  'Overview',
  'Budget',
  'Advertisements',
  'Creative Assets',
  'Performance',
  'Evidence',
  'Agent Decisions',
  'Experiments',
  'Reports',
] as const;

export function CampaignDetailPage() {
  const { id } = useParams();
  const { notify } = useToast();
  const [tab, setTab] = useState<(typeof TABS)[number]>('Overview');
  const [detail, setDetail] = useState<any>(null);
  const [scopeForm, setScopeForm] = useState({ name: '', region: '', platform: 'Facebook', max_spend_usd: 200 });
  const [adForm, setAdForm] = useState({ name: '', ad_copy: '', cta: 'Shop Now', max_spend_usd: 150 });

  async function load() {
    if (!id) return;
    try {
      const res = await saasApi.campaignDetail(id);
      setDetail(res);
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  useEffect(() => {
    load();
  }, [id]);

  async function addScope(e: React.FormEvent) {
    e.preventDefault();
    if (!id) return;
    await saasApi.addScope(id, scopeForm);
    notify('Scope added.', 'success');
    setScopeForm({ name: '', region: '', platform: 'Facebook', max_spend_usd: 200 });
    load();
  }

  async function addAd(e: React.FormEvent) {
    e.preventDefault();
    if (!id) return;
    await saasApi.addAd(id, adForm);
    notify('Ad variant added.', 'success');
    setAdForm({ name: '', ad_copy: '', cta: 'Shop Now', max_spend_usd: 150 });
    load();
  }

  if (!detail) return <div className="card">Loading campaign details...</div>;
  const c = detail.campaign;

  return (
    <>
      <div className="page-header">
        <div>
          <Link to="/app/campaigns" style={{ fontSize: 13 }}>← Back to Campaigns</Link>
          <h1 className="page-title">{c.name}</h1>
          <p className="page-subtitle">Objective: {c.objective} · Cutoff: {c.as_of} · Status: {c.status}</p>
        </div>
        <Link to="/app/assistant" className="btn btn-primary">Ask H&amp;R AI About This Campaign</Link>
      </div>

      <div className="tabs">
        {TABS.map((t) => (
          <button key={t} className={`tab-btn ${tab === t ? 'active' : ''}`} onClick={() => setTab(t)}>{t}</button>
        ))}
      </div>

      {tab === 'Overview' && (
        <div className="card">
          <h3 className="card-title">Campaign Overview</h3>
          <p>{c.description || 'No description provided.'}</p>
          <div className="alert alert-info"><strong>Brief:</strong> {c.brief_text || 'None'}</div>
          <div style={{ marginTop: 10, fontSize: 13 }}><strong>Target Audience:</strong> {c.target_audience || 'General'}</div>
        </div>
      )}

      {tab === 'Budget' && (
        <div className="card">
          <h3 className="card-title">Budget &amp; Eligible Scopes</h3>
          <div style={{ marginBottom: 14 }}>Total Budget: <strong>${c.budget_usd}</strong> · Allocated: <strong>${c.allocated_budget_usd}</strong> · Remaining: <strong>${c.remaining_budget_usd}</strong></div>
          <form onSubmit={addScope} className="form-grid" style={{ marginBottom: 14 }}>
            <input className="input" required placeholder="Scope Name (e.g. NYC iOS)" value={scopeForm.name} onChange={(e) => setScopeForm({ ...scopeForm, name: e.target.value })} />
            <input className="input" placeholder="Region" value={scopeForm.region} onChange={(e) => setScopeForm({ ...scopeForm, region: e.target.value })} />
            <input className="input" type="number" placeholder="Cap USD" value={scopeForm.max_spend_usd} onChange={(e) => setScopeForm({ ...scopeForm, max_spend_usd: Number(e.target.value) })} />
            <button className="btn btn-primary" type="submit"><Plus size={14} /> Add Scope</button>
          </form>
          <table>
            <thead><tr><th>Scope</th><th>Region</th><th>Platform</th><th>Eligible</th><th>Cap</th></tr></thead>
            <tbody>
              {(detail.scopes || []).map((s: any) => (
                <tr key={s.id}><td>{s.name}</td><td>{s.region}</td><td>{s.platform}</td><td>{String(s.eligible)}</td><td>${s.max_spend_usd}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === 'Advertisements' && (
        <div className="card">
          <h3 className="card-title">Ad Variants ({detail.ads.length})</h3>
          <form onSubmit={addAd} className="form-grid" style={{ marginBottom: 14 }}>
            <input className="input" required placeholder="Ad Variant Name" value={adForm.name} onChange={(e) => setAdForm({ ...adForm, name: e.target.value })} />
            <input className="input" placeholder="Ad Copy" value={adForm.ad_copy} onChange={(e) => setAdForm({ ...adForm, ad_copy: e.target.value })} />
            <input className="input" placeholder="CTA" value={adForm.cta} onChange={(e) => setAdForm({ ...adForm, cta: e.target.value })} />
            <button className="btn btn-primary" type="submit"><Plus size={14} /> Add Ad</button>
          </form>
          <table>
            <thead><tr><th>Name</th><th>Copy</th><th>CTA</th><th>Max Spend</th></tr></thead>
            <tbody>
              {(detail.ads || []).map((a: any) => (
                <tr key={a.id}><td><strong>{a.name}</strong></td><td>{a.ad_copy}</td><td>{a.cta}</td><td>{a.max_spend_usd ? `$${a.max_spend_usd}` : '-'}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === 'Creative Assets' && (
        <div className="card">
          <div className="card-title"><span>Creative Assets ({detail.creatives.length})</span><Link to="/app/creatives" className="btn">Open Creative Intelligence →</Link></div>
          {(detail.creatives || []).map((cr: any) => <div key={cr.id} className="alert" style={{ marginBottom: 6 }}>{cr.filename} ({cr.asset_type}, tone={cr.dominant_tone || 'n/a'})</div>)}
        </div>
      )}

      {tab === 'Performance' && (
        <div className="card">
          <h3 className="card-title">Performance &amp; Allocation Summary</h3>
          <p>Budget Allocated: <strong>${c.allocated_budget_usd}</strong> of <strong>${c.budget_usd}</strong> ({c.budget_usd > 0 ? ((c.allocated_budget_usd / c.budget_usd) * 100).toFixed(1) : 0}%).</p>
        </div>
      )}

      {tab === 'Evidence' && (
        <div className="card">
          <div className="card-title"><span>Evidence Records ({detail.evidence.length})</span><Link to="/app/evidence" className="btn">Open Evidence Explorer →</Link></div>
          {(detail.evidence || []).map((ev: any) => <div key={ev.id} className="alert" style={{ marginBottom: 6 }}><strong>{ev.title}:</strong> {ev.summary}</div>)}
        </div>
      )}

      {tab === 'Agent Decisions' && (
        <div className="card">
          <h3 className="card-title">Agent Decisions ({detail.agent_decisions.length})</h3>
          {(detail.agent_decisions || []).map((t: any) => (
            <div key={t.id} className="alert" style={{ marginBottom: 8 }}>
              <StatusBadge status={t.status} /> <strong>{t.task_type}:</strong> {t.result?.concise_summary || t.user_request}
            </div>
          ))}
        </div>
      )}

      {tab === 'Experiments' && (
        <div className="card">
          <div className="card-title"><span>Experiments ({detail.experiments.length})</span><Link to="/app/experiments" className="btn">Manage Experiments →</Link></div>
          {(detail.experiments || []).map((ex: any) => <div key={ex.id} className="alert" style={{ marginBottom: 6 }}><strong>{ex.name}</strong> ({ex.status}): {ex.hypothesis}</div>)}
        </div>
      )}

      {tab === 'Reports' && (
        <div className="card">
          <h3 className="card-title">Download Organization Reports</h3>
          <div style={{ display: 'flex', gap: 10 }}>
            <button className="btn btn-primary" onClick={() => saasApi.downloadCsvReport()}><Download size={14} /> Export CSV</button>
            <button className="btn" onClick={() => saasApi.downloadPdfReport()}><Download size={14} /> Export PDF</button>
          </div>
        </div>
      )}
    </>
  );
}

