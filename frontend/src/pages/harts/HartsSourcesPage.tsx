import React, { useEffect, useState } from 'react';
import { Database, Play, Plus, RefreshCw, Trash2, Upload } from 'lucide-react';
import { hartsApi } from '../../services/saasApi';
import { useToast } from '../../components/ui/ToastProvider';

export function HartsSourcesPage() {
  const { notify } = useToast();
  const [sources, setSources] = useState<any[]>([]);
  const [connectors, setConnectors] = useState<Record<string, any>>({});
  const [name, setName] = useState('');
  const [connectorType, setConnectorType] = useState('sqlite');
  const [configPath, setConfigPath] = useState('');
  const [host, setHost] = useState('localhost');
  const [database, setDatabase] = useState('');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');

  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [datasetName, setDatasetName] = useState('');
  const [uploading, setUploading] = useState(false);

  async function load() {
    try {
      const [sRes, cRes] = await Promise.all([hartsApi.sources(), hartsApi.connectors()]);
      setSources(sRes.sources || []);
      setConnectors(cRes.connectors || {});
    } catch (err: any) {
      notify(err.message || 'Failed to load sources', 'error');
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function handleCreateSource(e: React.FormEvent) {
    e.preventDefault();
    try {
      const config = connectorType === 'sqlite' ? { path: configPath } : { host, database, url: configPath };
      const credentials = username || password ? { username, password } : undefined;
      await hartsApi.createSource({ name, connector_type: connectorType, config, credentials });
      notify('Data source configured securely', 'success');
      setName('');
      setPassword('');
      load();
    } catch (err: any) {
      notify(err.message || 'Failed to create source', 'error');
    }
  }

  async function handleTest(id: string) {
    try {
      const res = await hartsApi.testSource(id);
      const ok = res.discovery?.connected;
      notify(ok ? `Connected! Tables: ${(res.discovery?.tables || []).join(', ') || 'none'}` : res.discovery?.error || 'Connection failed', ok ? 'success' : 'error');
      load();
    } catch (err: any) {
      notify(err.message || 'Test failed', 'error');
    }
  }

  async function handleIngestTable(sourceId: string, tableName: string) {
    try {
      await hartsApi.ingestSource(sourceId, { table_name: tableName });
      notify(`Table '${tableName}' ingested into Bronze Parquet`, 'success');
    } catch (err: any) {
      notify(err.message || 'Ingestion failed', 'error');
    }
  }

  async function handleUpload(e: React.FormEvent) {
    e.preventDefault();
    if (!uploadFile) return;
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append('file', uploadFile);
      if (datasetName) fd.append('name', datasetName);
      const res = await hartsApi.uploadDataset(fd);
      notify(`Ingested '${res.dataset.name}' (${res.dataset.row_count} rows) to Bronze`, 'success');
      setUploadFile(null);
      setDatasetName('');
    } catch (err: any) {
      notify(err.message || 'Upload failed', 'error');
    } finally {
      setUploading(false);
    }
  }

  return (
    <div style={{ display: 'grid', gap: 20 }}>
      <div className="page-header">
        <h1 style={{ margin: 0, fontSize: 24 }}>Data Sources & Ingestion Engine</h1>
        <p style={{ margin: '4px 0 0', color: 'var(--muted)' }}>
          Ingest CSV, Excel, JSON, Parquet files or connect SQLite, PostgreSQL, MySQL, REST APIs into immutable Bronze storage.
        </p>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: 16 }}>
        <form className="card" onSubmit={handleUpload} style={{ display: 'grid', gap: 12 }}>
          <h3 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}><Upload size={18} /> Direct File Ingestion (Bronze)</h3>
          <input className="input" placeholder="Dataset name (optional)" value={datasetName} onChange={(e) => setDatasetName(e.target.value)} />
          <input type="file" accept=".csv,.xlsx,.xls,.json,.parquet" onChange={(e) => setUploadFile(e.target.files?.[0] || null)} required />
          <button className="btn btn-primary" disabled={uploading || !uploadFile}>
            {uploading ? 'Ingesting...' : 'Ingest File to Bronze Lakehouse'}
          </button>
        </form>

        <form className="card" onSubmit={handleCreateSource} style={{ display: 'grid', gap: 10 }}>
          <h3 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}><Plus size={18} /> Configure Database / API Connector</h3>
          <input className="input" placeholder="Source name (e.g., Orders DB)" value={name} onChange={(e) => setName(e.target.value)} required />
          <select className="input" value={connectorType} onChange={(e) => setConnectorType(e.target.value)}>
            {Object.entries(connectors).map(([k, v]: any) => (
              <option key={k} value={k}>{k.toUpperCase()} ({v.status})</option>
            ))}
          </select>
          {(connectorType === 'sqlite' || connectorType === 'rest_api') ? (
            <input className="input" placeholder={connectorType === 'sqlite' ? 'SQLite file path' : 'REST API URL'} value={configPath} onChange={(e) => setConfigPath(e.target.value)} />
          ) : (
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
              <input className="input" placeholder="Host" value={host} onChange={(e) => setHost(e.target.value)} />
              <input className="input" placeholder="Database" value={database} onChange={(e) => setDatabase(e.target.value)} />
              <input className="input" placeholder="Username" value={username} onChange={(e) => setUsername(e.target.value)} />
              <input className="input" type="password" placeholder="Password (encrypted)" value={password} onChange={(e) => setPassword(e.target.value)} />
            </div>
          )}
          <button className="btn btn-primary" type="submit">Save Encrypted Connector</button>
        </form>
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0, display: 'flex', alignItems: 'center', gap: 8 }}><Database size={18} /> Configured Data Sources ({sources.length})</h3>
        {sources.length === 0 ? (
          <p style={{ color: 'var(--muted)' }}>No external sources configured yet.</p>
        ) : (
          <div style={{ display: 'grid', gap: 10 }}>
            {sources.map((s) => {
              const tables = Object.keys(s.schema_metadata || {});
              return (
                <div key={s.id} style={{ padding: 12, borderRadius: 8, border: '1px solid var(--border)', display: 'grid', gap: 8 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                    <div>
                      <strong>{s.name}</strong> <span className="badge">{s.connector_type}</span>{' '}
                      <span className="badge">{s.status}</span>
                    </div>
                    <div style={{ display: 'flex', gap: 8 }}>
                      <button className="btn btn-secondary" onClick={() => handleTest(s.id)}><RefreshCw size={14} /> Test & Discover</button>
                      <button className="btn btn-secondary" onClick={() => hartsApi.deleteSource(s.id).then(load)}><Trash2 size={14} /></button>
                    </div>
                  </div>
                  {tables.length > 0 && (
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                      {tables.map((t) => (
                        <button key={t} className="btn btn-secondary" style={{ fontSize: 12, padding: '4px 10px' }} onClick={() => handleIngestTable(s.id, t)}>
                          <Play size={12} /> Ingest {t}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
