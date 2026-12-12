import React, { useEffect, useState } from 'react';
import { Sparkles, Trash2, Upload } from 'lucide-react';
import { saasApi } from '../../services/saasApi';
import { StatusBadge } from '../../components/StatusBadge';
import { useToast } from '../../components/ui/ToastProvider';

export function CreativesPage() {
  const { notify } = useToast();
  const [creatives, setCreatives] = useState<any[]>([]);
  const [campaigns, setCampaigns] = useState<any[]>([]);
  const [campaignId, setCampaignId] = useState('');
  const [uploading, setUploading] = useState(false);

  async function load() {
    try {
      const [crRes, cRes] = await Promise.all([saasApi.creatives(), saasApi.campaigns()]);
      setCreatives(crRes.creatives || []);
      setCampaigns(cRes.campaigns || []);
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function handleUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    const fd = new FormData();
    fd.append('file', file);
    if (campaignId) fd.append('campaign_id', campaignId);
    try {
      await saasApi.uploadCreative(fd);
      notify('Creative uploaded and analyzed.', 'success');
      load();
    } catch (err: any) {
      notify(err.message, 'error');
    } finally {
      setUploading(false);
    }
  }

  async function runBrandCheck(id: string) {
    try {
      await saasApi.analyzeCreative(id);
      notify('Brand & metadata check updated.', 'success');
      load();
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  async function remove(id: string) {
    await saasApi.deleteCreative(id);
    notify('Creative removed.', 'info');
    load();
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Creative Intelligence</h1>
          <p className="page-subtitle">Upload images and videos for real resolution, metadata, and Pillow foreground-tone analysis.</p>
        </div>
        <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
          <select className="select" style={{ width: 220 }} value={campaignId} onChange={(e) => setCampaignId(e.target.value)}>
            <option value="">Associate Campaign (Optional)</option>
            {campaigns.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
          <label className="btn btn-primary">
            <Upload size={14} /> {uploading ? 'Uploading...' : 'Upload Media'}
            <input type="file" hidden accept=".png,.jpg,.jpeg,.webp,.mp4,.mov,.webm" onChange={handleUpload} />
          </label>
        </div>
      </div>

      {creatives.length === 0 ? (
        <div className="card"><div className="alert alert-info">No creative assets uploaded yet. Upload a PNG/JPG/WebP or MP4 above.</div></div>
      ) : (
        <div className="grid grid-3">
          {creatives.map((item) => (
            <div key={item.id} className="card" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <strong style={{ fontSize: 14, overflow: 'hidden', textOverflow: 'ellipsis' }}>{item.filename}</strong>
                <StatusBadge status={item.asset_type} />
              </div>
              <div style={{ fontSize: 12, color: '#646a86' }}>
                {item.width ? `${item.width}×${item.height} px · Tone: ${item.dominant_tone}` : `${(item.file_size_bytes / 1024).toFixed(1)} KB`}
              </div>
              <div className="alert" style={{ fontSize: 12, padding: 8 }}>
                {item.analysis?.note || item.analysis?.inspection_method}
              </div>
              <div style={{ display: 'flex', gap: 8, marginTop: 'auto' }}>
                <button className="btn" style={{ flex: 1, fontSize: 12 }} onClick={() => runBrandCheck(item.id)}>
                  <Sparkles size={13} /> Analyze Brand Fit
                </button>
                <button className="btn" style={{ padding: '6px 10px' }} onClick={() => remove(item.id)}>
                  <Trash2 size={13} />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </>
  );
}

