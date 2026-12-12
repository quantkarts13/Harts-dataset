import React, { useEffect, useState } from 'react';
import { Plug, Trash2 } from 'lucide-react';
import { saasApi } from '../../services/saasApi';
import { StatusBadge } from '../../components/StatusBadge';
import { useToast } from '../../components/ui/ToastProvider';
import { useAuth } from '../../contexts/AuthContext';

export function SettingsPage() {
  const { user, refreshMe, hasPermission } = useAuth();
  const { notify } = useToast();
  const [profileName, setProfileName] = useState(user?.full_name || '');
  const [orgForm, setOrgForm] = useState({ name: '', industry: '', products_services: '', brand_guidelines: '', default_timezone: 'UTC' });
  const [integrations, setIntegrations] = useState<any[]>([]);
  const [sessions, setSessions] = useState<any[]>([]);
  const [intForm, setIntForm] = useState({ provider: 'ollama_local', display_name: 'Local Ollama', endpoint: 'http://localhost:11434' });
  const [pwForm, setPwForm] = useState({ current_password: '', new_password: '' });

  async function load() {
    try {
      const [orgRes, intRes, sessRes] = await Promise.all([
        saasApi.currentOrg(),
        saasApi.integrations(),
        saasApi.sessions(),
      ]);
      setOrgForm({
        name: orgRes.name || '',
        industry: orgRes.industry || '',
        products_services: orgRes.products_services || '',
        brand_guidelines: orgRes.brand_guidelines || '',
        default_timezone: orgRes.default_timezone || 'UTC',
      });
      setIntegrations(intRes.integrations || []);
      setSessions(sessRes.sessions || []);
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function saveProfile(e: React.FormEvent) {
    e.preventDefault();
    await saasApi.updateProfile({ full_name: profileName });
    await refreshMe();
    notify('Profile updated.', 'success');
  }

  async function saveOrg(e: React.FormEvent) {
    e.preventDefault();
    await saasApi.updateOrg(orgForm);
    await refreshMe();
    notify('Organization context updated.', 'success');
  }

  async function changePw(e: React.FormEvent) {
    e.preventDefault();
    try {
      await saasApi.changePassword(pwForm);
      notify('Password updated.', 'success');
      setPwForm({ current_password: '', new_password: '' });
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  async function addIntegration(e: React.FormEvent) {
    e.preventDefault();
    await saasApi.connectIntegration({
      provider: intForm.provider,
      display_name: intForm.display_name,
      config: { endpoint: intForm.endpoint },
    });
    notify('Integration connected.', 'success');
    load();
  }

  async function removeIntegration(id: string) {
    await saasApi.disconnectIntegration(id);
    notify('Integration disconnected.', 'info');
    load();
  }

  async function revokeSession(id: string) {
    await saasApi.revokeSession(id);
    notify('Session revoked.', 'info');
    load();
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Settings &amp; Integrations</h1>
          <p className="page-subtitle">Manage your profile, organization context used by H&amp;R AI Assistant, active sessions, and connected services.</p>
        </div>
      </div>

      <div className="grid grid-2">
        <form className="card" onSubmit={saveProfile}>
          <h3 className="card-title">Profile Settings</h3>
          <div className="field"><label>Full Name</label><input className="input" value={profileName} onChange={(e) => setProfileName(e.target.value)} /></div>
          <button className="btn btn-primary" type="submit" style={{ marginTop: 12 }}>Save Profile</button>
        </form>

        <form className="card" onSubmit={changePw}>
          <h3 className="card-title">Change Password</h3>
          <div className="form-grid">
            <input className="input" type="password" required placeholder="Current password" value={pwForm.current_password} onChange={(e) => setPwForm({ ...pwForm, current_password: e.target.value })} />
            <input className="input" type="password" minLength={8} required placeholder="New password" value={pwForm.new_password} onChange={(e) => setPwForm({ ...pwForm, new_password: e.target.value })} />
          </div>
          <button className="btn btn-primary" type="submit" style={{ marginTop: 12 }}>Update Password</button>
        </form>
      </div>

      <form className="card" onSubmit={saveOrg}>
        <h3 className="card-title">Organization Profile &amp; AI Context</h3>
        <div className="form-grid">
          <div className="field"><label>Organization Name</label><input className="input" value={orgForm.name} onChange={(e) => setOrgForm({ ...orgForm, name: e.target.value })} /></div>
          <div className="field"><label>Industry</label><input className="input" value={orgForm.industry} onChange={(e) => setOrgForm({ ...orgForm, industry: e.target.value })} /></div>
          <div className="field"><label>Timezone</label><input className="input" value={orgForm.default_timezone} onChange={(e) => setOrgForm({ ...orgForm, default_timezone: e.target.value })} /></div>
        </div>
        <div className="field" style={{ marginTop: 10 }}><label>Products &amp; Services</label><textarea className="textarea" value={orgForm.products_services} onChange={(e) => setOrgForm({ ...orgForm, products_services: e.target.value })} /></div>
        <div className="field" style={{ marginTop: 10 }}><label>Brand Guidelines</label><textarea className="textarea" value={orgForm.brand_guidelines} onChange={(e) => setOrgForm({ ...orgForm, brand_guidelines: e.target.value })} /></div>
        {hasPermission('org:write') && <button className="btn btn-primary" type="submit" style={{ marginTop: 12 }}>Save Organization Settings</button>}
      </form>

      <div className="card">
        <h3 className="card-title">Connected Integrations ({integrations.length})</h3>
        {hasPermission('integration:manage') && (
          <form onSubmit={addIntegration} className="form-grid" style={{ marginBottom: 14 }}>
            <select className="select" value={intForm.provider} onChange={(e) => setIntForm({ ...intForm, provider: e.target.value })}>
              <option value="ollama_local">Ollama Local LLM</option>
              <option value="meta_ads">Meta Ads</option>
              <option value="google_ads">Google Ads</option>
              <option value="webhook">Custom Webhook</option>
            </select>
            <input className="input" required placeholder="Display Name" value={intForm.display_name} onChange={(e) => setIntForm({ ...intForm, display_name: e.target.value })} />
            <input className="input" placeholder="Endpoint URL" value={intForm.endpoint} onChange={(e) => setIntForm({ ...intForm, endpoint: e.target.value })} />
            <button className="btn btn-primary" type="submit"><Plug size={14} /> Connect</button>
          </form>
        )}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {integrations.map((i) => (
            <div key={i.id} className="alert" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <div><strong>{i.display_name}</strong> (<span className="mono">{i.provider}</span>) <StatusBadge status="completed" label={i.status} /></div>
              {hasPermission('integration:manage') && <button className="btn" onClick={() => removeIntegration(i.id)}><Trash2 size={13} /></button>}
            </div>
          ))}
        </div>
      </div>

      <div className="card">
        <h3 className="card-title">Active Sessions ({sessions.length})</h3>
        {sessions.map((s) => (
          <div key={s.id} className="alert" style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6 }}>
            <span className="mono">{s.user_agent || 'Browser Session'} · Expires {new Date(s.expires_at).toLocaleDateString()}</span>
            <button className="btn" style={{ padding: '4px 10px', fontSize: 12 }} onClick={() => revokeSession(s.id)}>Revoke</button>
          </div>
        ))}
      </div>
    </>
  );
}

