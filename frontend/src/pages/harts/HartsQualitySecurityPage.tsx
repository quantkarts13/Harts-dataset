import React, { useEffect, useState } from 'react';
import { Lock, Play, ShieldAlert, ShieldCheck } from 'lucide-react';
import { hartsApi } from '../../services/saasApi';
import { useToast } from '../../components/ui/ToastProvider';
import { HartsAddDatasetButton } from '../../components/harts/HartsAddDatasetModal';

export function HartsQualitySecurityPage() {
  const { notify } = useToast();
  const [datasets, setDatasets] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState('');
  const [quality, setQuality] = useState<any>(null);
  const [security, setSecurity] = useState<any>({ findings: [], quarantine: [] });
  const [privacy, setPrivacy] = useState<any>(null);

  async function loadAll(id: string) {
    if (!id) return;
    try {
      const [qRes, sRes] = await Promise.all([hartsApi.getQuality(id), hartsApi.getSecurity(id)]);
      setQuality(qRes.quality);
      setSecurity(sRes);
    } catch (err: any) {
      notify(err.message || 'Load failed', 'error');
    }
  }

  useEffect(() => {
    hartsApi.datasets().then((res) => {
      const list = res.datasets || [];
      setDatasets(list);
      if (list.length > 0) setSelectedId(list[0].id);
    });
  }, []);

  useEffect(() => {
    if (selectedId) loadAll(selectedId);
  }, [selectedId]);

  async function runQuality() {
    const res = await hartsApi.runQuality(selectedId);
    setQuality(res);
    notify(`Quality Score: ${res.overall_score}/100`, 'success');
  }

  async function runSecurity() {
    const res = await hartsApi.runSecurityScan(selectedId);
    notify(`Security scan complete: ${res.findings_count} finding(s), ${res.quarantined_count} quarantined`, 'success');
    loadAll(selectedId);
  }

  async function runPrivacy(applyMasking: boolean) {
    const res = await hartsApi.runPrivacyScan(selectedId, applyMasking);
    setPrivacy(res);
    notify(res.pii_detected ? `PII detected in ${res.pii_columns.length} column(s)` : 'No PII detected', 'success');
  }

  return (
    <div style={{ display: 'grid', gap: 20 }}>
      <div className="page-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <div>
          <h1 style={{ margin: 0, fontSize: 24 }}>Quality, Security & Privacy Center</h1>
          <p style={{ margin: '4px 0 0', color: 'var(--muted)' }}>
            8-Dimension Quality Scoring, IsolationForest Security & Quarantine Review, and PII Privacy Masking.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <select className="input" value={selectedId} onChange={(e) => setSelectedId(e.target.value)}>
            {datasets.length === 0 && <option value="">No datasets</option>}
            {datasets.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
          <HartsAddDatasetButton
            compact
            onAdded={(newId) => {
              hartsApi.datasets().then((res) => {
                const list = res.datasets || [];
                setDatasets(list);
                if (newId) setSelectedId(newId);
                else if (list.length > 0) setSelectedId(list[0].id);
              });
            }}
          />
          <button className="btn btn-primary" disabled={!selectedId} onClick={runQuality}><Play size={14} /> Run Quality</button>
          <button className="btn btn-secondary" disabled={!selectedId} onClick={runSecurity}><ShieldAlert size={14} /> Security Scan</button>
          <button className="btn btn-secondary" disabled={!selectedId} onClick={() => runPrivacy(false)}><Lock size={14} /> Scan PII</button>
          <button className="btn btn-secondary" disabled={!selectedId} onClick={() => runPrivacy(true)}>Mask PII</button>
        </div>
      </div>

      {quality && (
        <div className="card">
          <h3 style={{ marginTop: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
            <ShieldCheck size={18} /> Overall Data Quality Score: {quality.overall_score}/100
          </h3>
          <p style={{ fontSize: 12, color: 'var(--muted)' }}>{quality.methodology}</p>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 10, marginBottom: 14 }}>
            {Object.entries(quality.dimensions || {}).map(([dim, score]: any) => (
              <div key={dim} style={{ padding: 10, borderRadius: 8, border: '1px solid var(--border)' }}>
                <div style={{ fontSize: 12, textTransform: 'capitalize', color: 'var(--muted)' }}>{dim}</div>
                <div style={{ fontSize: 20, fontWeight: 700 }}>{score}%</div>
              </div>
            ))}
          </div>
          {quality.issues?.length > 0 && (
            <table className="table">
              <thead><tr><th>Column</th><th>Dimension</th><th>Severity</th><th>Description</th><th>Recommended Fix</th></tr></thead>
              <tbody>
                {quality.issues.map((iss: any, idx: number) => (
                  <tr key={idx}>
                    <td>{iss.column}</td><td>{iss.dimension}</td><td><span className="badge">{iss.severity}</span></td><td>{iss.description}</td><td>{iss.recommended_fix}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {privacy && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Privacy & PII Assessment ({privacy.classification})</h3>
          {privacy.pii_columns?.length === 0 ? (
            <p style={{ color: 'var(--muted)' }}>No PII patterns detected.</p>
          ) : (
            <ul>
              {privacy.pii_columns.map((c: any) => (
                <li key={c.column}><strong>{c.column}</strong>: {c.pii_types.join(', ')}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Security Findings & Quarantined Records (Never Auto-Deleted)</h3>
        {security.findings?.length === 0 ? (
          <p style={{ color: 'var(--muted)' }}>No security findings recorded for this dataset.</p>
        ) : (
          <div style={{ display: 'grid', gap: 10 }}>
            {security.findings.map((f: any) => (
              <div key={f.id} style={{ padding: 12, borderRadius: 8, border: '1px solid var(--border)' }}>
                <strong>{f.finding_type}</strong> · <span className="badge">{f.severity}</span> · Confidence: {(f.confidence * 100).toFixed(0)}% · {f.affected_records_count} rows
                <div style={{ fontSize: 13, marginTop: 4 }}>{f.detection_reason}</div>
                <div style={{ fontSize: 12, color: 'var(--muted)' }}>Action: {f.recommended_action}</div>
              </div>
            ))}
          </div>
        )}
        {security.quarantine?.length > 0 && (
          <div style={{ marginTop: 14 }}>
            <h4>Quarantine Queue ({security.quarantine.length})</h4>
            {security.quarantine.map((q: any) => (
              <div key={q.id} style={{ padding: 10, border: '1px solid var(--border)', borderRadius: 8, display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                <span>Rows {JSON.stringify(q.row_indices)} · Status: <strong>{q.status}</strong></span>
                <div style={{ display: 'flex', gap: 6 }}>
                  <button className="btn btn-secondary" onClick={() => hartsApi.resolveQuarantine(q.id, 'approve_release').then(() => loadAll(selectedId))}>Release</button>
                  <button className="btn btn-primary" onClick={() => hartsApi.resolveQuarantine(q.id, 'confirm_quarantine').then(() => loadAll(selectedId))}>Confirm Quarantine</button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
