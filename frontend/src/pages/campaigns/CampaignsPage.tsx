import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Archive, Plus, Trash2 } from 'lucide-react';
import { saasApi } from '../../services/saasApi';
import { StatusBadge } from '../../components/StatusBadge';
import { useToast } from '../../components/ui/ToastProvider';
import { useAuth } from '../../contexts/AuthContext';
import type { CampaignItem } from '../../types/saas';

export function CampaignsPage() {
  const { notify } = useToast();
  const { hasPermission } = useAuth();
  const [campaigns, setCampaigns] = useState<CampaignItem[]>([]);
  const [presets, setPresets] = useState<any[]>([]);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [sortBy, setSortBy] = useState('created_at');
  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState({
    name: '',
    source_campaign_id: '',
    objective: 'cost_per_outcome',
    success_event: 'fulfilled_order',
    budget_usd: 500,
    as_of: '2026-12-31',
    target_audience: '',
    brief_text: '',
  });

  async function load() {
    try {
      const [res, preRes] = await Promise.all([
        saasApi.campaigns({ search, status: statusFilter, sort_by: sortBy }),
        saasApi.competitionPresets(),
      ]);
      setCampaigns(res.campaigns || []);
      setPresets(preRes.presets || []);
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  useEffect(() => {
    load();
  }, [search, statusFilter, sortBy]);

  function applyPreset(sourceId: string) {
    const p = presets.find((x) => x.source_campaign_id === sourceId);
    if (!p) return;
    setForm({
      ...form,
      name: p.name,
      source_campaign_id: p.source_campaign_id,
      objective: p.objective,
      success_event: p.success_event,
      budget_usd: p.sample_budget_usd,
      as_of: p.as_of,
      brief_text: p.brief_text,
    });
  }

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    try {
      await saasApi.createCampaign({
        ...form,
        source_campaign_id: form.source_campaign_id || null,
        budget_usd: Number(form.budget_usd),
      });
      notify('Campaign created.', 'success');
      setShowCreate(false);
      load();
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  async function handleArchive(id: string) {
    try {
      await saasApi.archiveCampaign(id);
      notify('Campaign archived.', 'info');
      load();
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  async function handleDelete(id: string) {
    if (!window.confirm('Delete this campaign permanently?')) return;
    try {
      await saasApi.deleteCampaign(id);
      notify('Campaign deleted.', 'info');
      load();
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Campaigns</h1>
          <p className="page-subtitle">Create, configure, search, and manage advertising campaigns in your organization.</p>
        </div>
        {hasPermission('campaign:write') && (
          <button className="btn btn-primary" onClick={() => setShowCreate(!showCreate)}>
            <Plus size={15} /> {showCreate ? 'Close Form' : 'New Campaign'}
          </button>
        )}
      </div>

      {showCreate && (
        <form className="card" onSubmit={handleCreate}>
          <h3 className="card-title">Create Campaign</h3>
          <div className="form-grid">
            <div className="field">
              <label>Import Archive Preset (Optional)</label>
              <select className="select" value={form.source_campaign_id} onChange={(e) => applyPreset(e.target.value)}>
                <option value="">-- Custom Organization Campaign --</option>
                {presets.map((p) => (
                  <option key={p.source_campaign_id} value={p.source_campaign_id}>{p.source_campaign_id}: {p.name}</option>
                ))}
              </select>
            </div>
            <div className="field">
              <label>Campaign Name</label>
              <input className="input" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </div>
            <div className="field">
              <label>Objective</label>
              <select className="select" value={form.objective} onChange={(e) => setForm({ ...form, objective: e.target.value })}>
                <option value="cost_per_outcome">cost_per_outcome</option>
                <option value="max_confirmed_outcomes">max_confirmed_outcomes</option>
                <option value="net_value">net_value</option>
              </select>
            </div>
            <div className="field">
              <label>Budget (USD)</label>
              <input className="input" type="number" min="0" required value={form.budget_usd} onChange={(e) => setForm({ ...form, budget_usd: Number(e.target.value) })} />
            </div>
            <div className="field">
              <label>Success Event</label>
              <input className="input" required value={form.success_event} onChange={(e) => setForm({ ...form, success_event: e.target.value })} />
            </div>
            <div className="field">
              <label>Evidence Cutoff (as_of)</label>
              <input className="input" type="date" value={form.as_of} onChange={(e) => setForm({ ...form, as_of: e.target.value })} />
            </div>
          </div>
          <div className="field" style={{ marginTop: 10 }}>
            <label>Campaign Brief / Target Audience</label>
            <textarea className="textarea" value={form.brief_text} onChange={(e) => setForm({ ...form, brief_text: e.target.value })} />
          </div>
          <button className="btn btn-primary" type="submit" style={{ marginTop: 12 }}>Save Campaign</button>
        </form>
      )}

      <div className="card">
        <div className="form-grid" style={{ marginBottom: 14 }}>
          <input className="input" placeholder="Search campaigns..." value={search} onChange={(e) => setSearch(e.target.value)} />
          <select className="select" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="">All Statuses</option>
            <option value="active">Active</option>
            <option value="draft">Draft</option>
            <option value="paused">Paused</option>
            <option value="archived">Archived</option>
          </select>
          <select className="select" value={sortBy} onChange={(e) => setSortBy(e.target.value)}>
            <option value="created_at">Sort: Newest</option>
            <option value="budget_usd">Sort: Budget</option>
            <option value="name">Sort: Name</option>
          </select>
        </div>

        {campaigns.length === 0 ? (
          <div className="alert alert-info">No campaigns match your filters. Create one above to get started.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Name</th><th>Objective</th><th>Budget</th><th>Allocated</th><th>Status</th><th>Actions</th></tr></thead>
              <tbody>
                {campaigns.map((c) => (
                  <tr key={c.id}>
                    <td>
                      <Link to={`/app/campaigns/${c.id}`} style={{ fontWeight: 700 }}>{c.name}</Link>
                      {c.source_campaign_id && <div className="mono" style={{ color: '#646a86' }}>Preset: {c.source_campaign_id}</div>}
                    </td>
                    <td className="mono">{c.objective}</td>
                    <td>${c.budget_usd.toFixed(2)}</td>
                    <td>${c.allocated_budget_usd.toFixed(2)}</td>
                    <td><StatusBadge status={c.status} /></td>
                    <td>
                      <div style={{ display: 'flex', gap: 6 }}>
                        <Link to={`/app/campaigns/${c.id}`} className="btn" style={{ padding: '4px 10px', fontSize: 12 }}>Open</Link>
                        {hasPermission('campaign:write') && c.status !== 'archived' && (
                          <button className="btn" style={{ padding: '4px 8px' }} title="Archive" onClick={() => handleArchive(c.id)}><Archive size={13} /></button>
                        )}
                        {hasPermission('campaign:delete') && (
                          <button className="btn" style={{ padding: '4px 8px' }} title="Delete" onClick={() => handleDelete(c.id)}><Trash2 size={13} /></button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  );
}

