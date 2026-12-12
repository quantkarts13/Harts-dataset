import React, { useEffect, useState } from 'react';
import { Plus } from 'lucide-react';
import { saasApi } from '../../services/saasApi';
import { StatusBadge } from '../../components/StatusBadge';
import { useToast } from '../../components/ui/ToastProvider';

export function ExperimentsPage() {
  const { notify } = useToast();
  const [data, setData] = useState<any>({ organization_experiments: [], archive_experiments: [] });
  const [campaigns, setCampaigns] = useState<any[]>([]);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState({
    campaign_id: '',
    name: '',
    hypothesis: '',
    control_arm: 'Current creative',
    treatment_arm: 'New opening cut',
    varied_element: 'Opening scene',
    held_fixed: 'Audience, placement, offer, CTA, daily spend',
    primary_metric: 'cost_per_outcome',
    secondary_metric: '',
    estimated_cost_usd: 50,
  });

  async function load() {
    try {
      const [exRes, cRes] = await Promise.all([saasApi.experiments(), saasApi.campaigns()]);
      setData(exRes);
      setCampaigns(cRes.campaigns || []);
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function createExp(e: React.FormEvent) {
    e.preventDefault();
    try {
      await saasApi.createExperiment({
        ...form,
        campaign_id: form.campaign_id || null,
        estimated_cost_usd: Number(form.estimated_cost_usd),
      });
      notify('Experiment proposal created.', 'success');
      setShowForm(false);
      load();
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">A/B Comparisons &amp; Experiments</h1>
          <p className="page-subtitle">Design isolated A/B experiments and inspect verified historical test comparisons.</p>
        </div>
        <button className="btn btn-primary" onClick={() => setShowForm(!showForm)}><Plus size={14} /> Propose Experiment</button>
      </div>

      {showForm && (
        <form className="card" onSubmit={createExp}>
          <h3 className="card-title">Design Isolated A/B Experiment</h3>
          <div className="form-grid">
            <div className="field">
              <label>Campaign</label>
              <select className="select" value={form.campaign_id} onChange={(e) => setForm({ ...form, campaign_id: e.target.value })}>
                <option value="">Optional</option>
                {campaigns.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
            </div>
            <div className="field"><label>Experiment Name</label><input className="input" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
            <div className="field"><label>Varied Element</label><input className="input" required value={form.varied_element} onChange={(e) => setForm({ ...form, varied_element: e.target.value })} /></div>
            <div className="field"><label>Estimated Cost (USD)</label><input className="input" type="number" min="0" value={form.estimated_cost_usd} onChange={(e) => setForm({ ...form, estimated_cost_usd: Number(e.target.value) })} /></div>
            <div className="field"><label>Control Arm</label><input className="input" required value={form.control_arm} onChange={(e) => setForm({ ...form, control_arm: e.target.value })} /></div>
            <div className="field"><label>Treatment Arm</label><input className="input" required value={form.treatment_arm} onChange={(e) => setForm({ ...form, treatment_arm: e.target.value })} /></div>
          </div>
          <div className="field" style={{ marginTop: 10 }}><label>Hypothesis</label><textarea className="textarea" required value={form.hypothesis} onChange={(e) => setForm({ ...form, hypothesis: e.target.value })} /></div>
          <button className="btn btn-primary" type="submit" style={{ marginTop: 10 }}>Save Experiment</button>
        </form>
      )}

      <div className="card">
        <h2 className="card-title">Organization Experiments ({data.organization_experiments?.length || 0})</h2>
        {(data.organization_experiments || []).length === 0 ? (
          <div className="alert alert-info">No organization experiments yet. Propose one above.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Name</th><th>Status</th><th>Control vs Treatment</th><th>Hypothesis</th><th>Cost</th></tr></thead>
              <tbody>
                {data.organization_experiments.map((ex: any) => (
                  <tr key={ex.id}>
                    <td><strong>{ex.name}</strong></td>
                    <td><StatusBadge status={ex.status} /></td>
                    <td>{ex.control_arm} vs {ex.treatment_arm}</td>
                    <td>{ex.hypothesis}</td>
                    <td>{ex.estimated_cost_usd ? `$${ex.estimated_cost_usd}` : '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="card">
        <h2 className="card-title">Verified Archive A/B Comparisons ({data.archive_experiments?.length || 0})</h2>
        <div className="table-wrap" style={{ maxHeight: 360 }}>
          <table>
            <thead><tr><th>ID</th><th>Status</th><th>Arms</th><th>Finding</th></tr></thead>
            <tbody>
              {(data.archive_experiments || []).map((ex: any) => (
                <tr key={ex.comparison_id}>
                  <td className="mono">{ex.comparison_id}</td>
                  <td><StatusBadge status={ex.experiment_status} /></td>
                  <td>{(ex.arms || []).join(' vs ')}</td>
                  <td style={{ fontSize: 12 }}>{ex.finding}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}

