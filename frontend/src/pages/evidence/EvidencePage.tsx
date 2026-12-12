import React, { useEffect, useState } from 'react';
import { Upload } from 'lucide-react';
import { saasApi } from '../../services/saasApi';
import { StatusBadge } from '../../components/StatusBadge';
import { useToast } from '../../components/ui/ToastProvider';

export function EvidencePage() {
  const { notify } = useToast();
  const [evidence, setEvidence] = useState<any[]>([]);
  const [campaigns, setCampaigns] = useState<any[]>([]);
  const [search, setSearch] = useState('');
  const [campaignId, setCampaignId] = useState('');

  async function load() {
    try {
      const [evRes, cRes] = await Promise.all([
        saasApi.evidence({ search, campaign_id: campaignId }),
        saasApi.campaigns(),
      ]);
      setEvidence(evRes.evidence || []);
      setCampaigns(cRes.campaigns || []);
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  useEffect(() => {
    load();
  }, [search, campaignId]);

  async function handleCsvUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    if (campaignId) fd.append('campaign_id', campaignId);
    try {
      const res = await saasApi.uploadCsvEvidence(fd);
      notify(`Ingested ${res.row_count} rows from ${file.name}.`, 'success');
      load();
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Evidence Explorer</h1>
          <p className="page-subtitle">Browse verified records, upload CSV/Excel campaign snapshots, and trace recommendations to source IDs.</p>
        </div>
        <label className="btn btn-primary">
          <Upload size={14} /> Upload CSV / Excel
          <input type="file" hidden accept=".csv,.xlsx,.xls" onChange={handleCsvUpload} />
        </label>
      </div>

      <div className="card">
        <div className="form-grid" style={{ marginBottom: 14 }}>
          <input className="input" placeholder="Search evidence title, source ID, or summary..." value={search} onChange={(e) => setSearch(e.target.value)} />
          <select className="select" value={campaignId} onChange={(e) => setCampaignId(e.target.value)}>
            <option value="">All Campaigns</option>
            {campaigns.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </div>

        <div className="table-wrap">
          <table>
            <thead><tr><th>Source Ref</th><th>Type</th><th>Title &amp; Summary</th><th>Effective Date</th><th>Verified</th></tr></thead>
            <tbody>
              {evidence.map((ev) => (
                <tr key={ev.id}>
                  <td className="mono">{ev.source_ref_id}</td>
                  <td><StatusBadge status={ev.source_type} /></td>
                  <td><strong>{ev.title}</strong><div style={{ fontSize: 12, color: '#646a86' }}>{ev.summary}</div></td>
                  <td>{ev.effective_date || '-'}</td>
                  <td><StatusBadge status={ev.verified ? 'PASS' : 'pending'} label={ev.verified ? 'Verified' : 'Unverified'} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}

