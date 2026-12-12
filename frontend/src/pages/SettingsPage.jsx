import React, { useEffect, useState } from 'react';
import { StatusBadge } from '../components/StatusBadge';
import { api, getApiBaseUrl, setApiBaseUrl } from '../services/api';

export function SettingsPage({ onRefreshHealth }) {
  const [settings, setSettings] = useState(null);
  const [modelsInfo, setModelsInfo] = useState(null);
  const [backendUrl, setBackendUrl] = useState(getApiBaseUrl());
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  async function load() {
    setError('');
    try {
      const [s, m] = await Promise.all([api.settings(), api.models()]);
      setSettings(s);
      setModelsInfo(m);
    } catch (err) {
      setError(err.message);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function handleSave(e) {
    e.preventDefault();
    setSaving(true);
    setMessage('');
    setError('');
    try {
      setApiBaseUrl(backendUrl);
      const updated = await api.updateSettings({
        ollama_base_url: settings.ollama_base_url,
        ollama_model: settings.ollama_model,
        operating_mode: settings.operating_mode,
        max_tool_calls: Number(settings.max_tool_calls),
        max_iterations: Number(settings.max_iterations),
        request_timeout_seconds: Number(settings.request_timeout_seconds),
      });
      setSettings(updated);
      await load();
      onRefreshHealth?.();
      setMessage('Settings saved to SQLite and active configuration updated.');
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Settings &amp; Local AI Configuration</h1>
          <p className="page-subtitle">
            Configure zero-cost Ollama local inference, deterministic fallback mode, iteration limits, and backend endpoint.
          </p>
        </div>
      </div>

      {error ? <div className="alert alert-error">{error}</div> : null}
      {message ? <div className="alert alert-info">{message}</div> : null}

      {settings ? (
        <form className="card" onSubmit={handleSave}>
          <h2 className="card-title">
            <span>Agent &amp; LLM Configuration</span>
            <StatusBadge status={settings.resolved_operating_mode} />
          </h2>

          <div className="form-grid">
            <div className="field">
              <label>Backend API URL (blank = same-origin / Vite proxy)</label>
              <input
                className="input"
                placeholder="e.g. http://localhost:8000 or https://your-api.onrender.com"
                value={backendUrl}
                onChange={(e) => setBackendUrl(e.target.value)}
              />
            </div>

            <div className="field">
              <label>Operating Mode</label>
              <select
                className="select"
                value={settings.operating_mode}
                onChange={(e) => setSettings({ ...settings, operating_mode: e.target.value })}
              >
                <option value="auto">auto (Local Ollama if reachable, else Deterministic Fallback)</option>
                <option value="local_ai">local_ai (Mode 1: Local Ollama)</option>
                <option value="free_hosted">free_hosted (Mode 2: Deterministic Fallback)</option>
              </select>
            </div>

            <div className="field">
              <label>Ollama Base URL (local server only)</label>
              <input
                className="input"
                value={settings.ollama_base_url}
                onChange={(e) => setSettings({ ...settings, ollama_base_url: e.target.value })}
              />
            </div>

            <div className="field">
              <label>Ollama Model</label>
              <input
                className="input"
                value={settings.ollama_model}
                onChange={(e) => setSettings({ ...settings, ollama_model: e.target.value })}
              />
            </div>

            <div className="field">
              <label>Max Tool Calls (1–25)</label>
              <input
                type="number"
                min="1"
                max="25"
                className="input"
                value={settings.max_tool_calls}
                onChange={(e) => setSettings({ ...settings, max_tool_calls: e.target.value })}
              />
            </div>

            <div className="field">
              <label>Max Iterations (1–20)</label>
              <input
                type="number"
                min="1"
                max="20"
                className="input"
                value={settings.max_iterations}
                onChange={(e) => setSettings({ ...settings, max_iterations: e.target.value })}
              />
            </div>

            <div className="field">
              <label>Request Timeout (seconds)</label>
              <input
                type="number"
                min="5"
                max="180"
                className="input"
                value={settings.request_timeout_seconds}
                onChange={(e) => setSettings({ ...settings, request_timeout_seconds: e.target.value })}
              />
            </div>
          </div>

          <div style={{ marginTop: 16, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
            <div style={{ fontSize: 13, color: '#94a3b8' }}>
              Ollama Reachable: <strong>{String(settings.ollama_reachable)}</strong> · Model Pulled: <strong>{String(settings.model_available)}</strong>
            </div>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? 'Saving...' : 'Save Configuration'}
            </button>
          </div>
        </form>
      ) : null}

      {modelsInfo ? (
        <div className="card">
          <h2 className="card-title">Recommended Lightweight Local Ollama Models (Zero Cost)</h2>
          <div style={{ fontSize: 13, color: '#94a3b8', marginBottom: 10 }}>
            Installed locally: {modelsInfo.installed_models?.length ? modelsInfo.installed_models.join(', ') : 'None detected on Ollama endpoint'}
          </div>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Model</th><th>Approx Size</th><th>Min RAM</th><th>Recommended For</th><th>Install Command</th></tr></thead>
              <tbody>
                {(modelsInfo.recommended_models || []).map((m) => (
                  <tr key={m.name}>
                    <td className="mono">{m.name}</td>
                    <td>{m.size_approx}</td>
                    <td>{m.min_ram_gb} GB</td>
                    <td>{m.recommended_for}</td>
                    <td className="mono">{m.pull_command}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}
    </>
  );
}

