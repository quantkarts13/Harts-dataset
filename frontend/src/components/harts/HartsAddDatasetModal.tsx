import React, { useRef, useState } from 'react';
import { Database, FileUp, FolderUp, Plus, X } from 'lucide-react';
import { hartsApi } from '../../services/saasApi';
import { useToast } from '../ui/ToastProvider';

interface HartsAddDatasetButtonProps {
  onAdded: (newDatasetId?: string) => void;
  compact?: boolean;
  label?: string;
}

const SUPPORTED_EXTS = ['.csv', '.tsv', '.txt', '.xlsx', '.xls', '.json', '.parquet'];

export function HartsAddDatasetButton({ onAdded, compact = false, label = 'Add Dataset / DB / Folder' }: HartsAddDatasetButtonProps) {
  const { notify } = useToast();
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<'files' | 'folder' | 'database'>('files');
  const [busy, setBusy] = useState(false);

  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [datasetName, setDatasetName] = useState('');
  const folderInputRef = useRef<HTMLInputElement | null>(null);

  const [dbName, setDbName] = useState('');
  const [connectorType, setConnectorType] = useState('sqlite');
  const [dbPath, setDbPath] = useState('');
  const [host, setHost] = useState('localhost');
  const [database, setDatabase] = useState('');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [discoveredTables, setDiscoveredTables] = useState<string[]>([]);
  const [createdSourceId, setCreatedSourceId] = useState<string>('');

  async function ingestFiles(files: File[]) {
    const valid = files.filter((f) => SUPPORTED_EXTS.some((ext) => f.name.toLowerCase().endsWith(ext)));
    if (valid.length === 0) {
      notify('No supported files (.csv, .xlsx, .xls, .json, .parquet) selected.', 'error');
      return;
    }
    setBusy(true);
    let lastId: string | undefined;
    let count = 0;
    try {
      for (const file of valid) {
        const fd = new FormData();
        fd.append('file', file);
        if (valid.length === 1 && datasetName.trim()) {
          fd.append('name', datasetName.trim());
        }
        const res = await hartsApi.uploadDataset(fd);
        lastId = res.dataset?.id;
        count += 1;
      }
      notify(`Ingested ${count} dataset(s) into Bronze Lakehouse`, 'success');
      setSelectedFiles([]);
      setDatasetName('');
      setOpen(false);
      onAdded(lastId);
    } catch (err: any) {
      notify(err.message || 'Upload failed', 'error');
    } finally {
      setBusy(false);
    }
  }

  async function handleConnectDb(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const config = connectorType === 'sqlite' || connectorType === 'rest_api'
        ? { path: dbPath, url: dbPath }
        : { host, database };
      const credentials = username || password ? { username, password } : undefined;
      const src = await hartsApi.createSource({
        name: dbName || `${connectorType}_source`,
        connector_type: connectorType,
        config,
        credentials,
      });
      setCreatedSourceId(src.id);
      const testRes = await hartsApi.testSource(src.id);
      const tables = testRes.discovery?.tables || [];
      setDiscoveredTables(tables);
      if (testRes.discovery?.connected) {
        notify(`Connected! Found ${tables.length} table(s). Click a table below to ingest.`, 'success');
      } else {
        notify(testRes.discovery?.error || 'Source saved, but connection test failed.', 'error');
      }
    } catch (err: any) {
      notify(err.message || 'Database connection failed', 'error');
    } finally {
      setBusy(false);
    }
  }

  async function handleIngestTable(tableName: string) {
    if (!createdSourceId) return;
    setBusy(true);
    try {
      const res = await hartsApi.ingestSource(createdSourceId, { table_name: tableName });
      notify(`Ingested table '${tableName}' into Bronze Lakehouse`, 'success');
      setOpen(false);
      onAdded(res.dataset?.id);
    } catch (err: any) {
      notify(err.message || 'Table ingestion failed', 'error');
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <button
        type="button"
        className={compact ? 'btn btn-secondary' : 'btn btn-primary'}
        title={label}
        onClick={() => setOpen(true)}
        style={compact ? { padding: '6px 10px', display: 'inline-flex', alignItems: 'center', gap: 4 } : undefined}
      >
        <Plus size={15} />
        {!compact && <span>{label}</span>}
      </button>

      {open && (
        <div
          style={{
            position: 'fixed',
            inset: 0,
            background: 'rgba(15, 23, 42, 0.55)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            zIndex: 1000,
            padding: 16,
          }}
        >
          <div className="card" style={{ width: '100%', maxWidth: 540, display: 'grid', gap: 14, position: 'relative' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <h3 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
                <Plus size={18} /> Add Dataset, Folder, or Database
              </h3>
              <button type="button" className="btn btn-secondary" style={{ padding: '4px 8px' }} onClick={() => setOpen(false)}>
                <X size={15} />
              </button>
            </div>

            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button type="button" className={`btn ${tab === 'files' ? 'btn-primary' : 'btn-secondary'}`} onClick={() => setTab('files')}>
                <FileUp size={14} /> Files
              </button>
              <button type="button" className={`btn ${tab === 'folder' ? 'btn-primary' : 'btn-secondary'}`} onClick={() => setTab('folder')}>
                <FolderUp size={14} /> Datasets Folder
              </button>
              <button type="button" className={`btn ${tab === 'database' ? 'btn-primary' : 'btn-secondary'}`} onClick={() => setTab('database')}>
                <Database size={14} /> Database File / DB
              </button>
            </div>

            {tab === 'files' && (
              <div style={{ display: 'grid', gap: 10 }}>
                <input
                  className="input"
                  placeholder="Dataset name (optional for single file)"
                  value={datasetName}
                  onChange={(e) => setDatasetName(e.target.value)}
                />
                <input
                  type="file"
                  multiple
                  accept=".csv,.tsv,.txt,.xlsx,.xls,.json,.parquet"
                  onChange={(e) => setSelectedFiles(Array.from(e.target.files || []))}
                />
                <div style={{ fontSize: 12, color: 'var(--muted)' }}>
                  Supports CSV, TSV, Excel (.xlsx/.xls), JSON, and Parquet. {selectedFiles.length} file(s) selected.
                </div>
                <button type="button" className="btn btn-primary" disabled={busy || selectedFiles.length === 0} onClick={() => ingestFiles(selectedFiles)}>
                  {busy ? 'Ingesting...' : 'Ingest File(s) to Bronze'}
                </button>
              </div>
            )}

            {tab === 'folder' && (
              <div style={{ display: 'grid', gap: 10 }}>
                <input
                  ref={(el) => {
                    folderInputRef.current = el;
                    if (el) {
                      el.setAttribute('webkitdirectory', '');
                      el.setAttribute('directory', '');
                    }
                  }}
                  type="file"
                  multiple
                  onChange={(e) => setSelectedFiles(Array.from(e.target.files || []))}
                />
                <div style={{ fontSize: 12, color: 'var(--muted)' }}>
                  Choose a folder — all CSV, Excel, JSON, and Parquet files inside will be ingested into Bronze Lakehouse.
                  ({selectedFiles.filter((f) => SUPPORTED_EXTS.some((ext) => f.name.toLowerCase().endsWith(ext))).length} supported file(s) found)
                </div>
                <button type="button" className="btn btn-primary" disabled={busy || selectedFiles.length === 0} onClick={() => ingestFiles(selectedFiles)}>
                  {busy ? 'Ingesting Folder...' : 'Ingest Folder Datasets'}
                </button>
              </div>
            )}

            {tab === 'database' && (
              <form onSubmit={handleConnectDb} style={{ display: 'grid', gap: 10 }}>
                <input className="input" placeholder="Connection Name (e.g., Local SQLite)" value={dbName} onChange={(e) => setDbName(e.target.value)} required />
                <select className="input" value={connectorType} onChange={(e) => setConnectorType(e.target.value)}>
                  <option value="sqlite">SQLite Database File (.db / .sqlite)</option>
                  <option value="postgresql">PostgreSQL</option>
                  <option value="mysql">MySQL</option>
                  <option value="rest_api">REST API</option>
                </select>
                {connectorType === 'sqlite' || connectorType === 'rest_api' ? (
                  <input
                    className="input"
                    placeholder={connectorType === 'sqlite' ? 'Path to .db / .sqlite file (e.g., D:\\data\\sales.db)' : 'REST API URL'}
                    value={dbPath}
                    onChange={(e) => setDbPath(e.target.value)}
                    required
                  />
                ) : (
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                    <input className="input" placeholder="Host" value={host} onChange={(e) => setHost(e.target.value)} />
                    <input className="input" placeholder="Database" value={database} onChange={(e) => setDatabase(e.target.value)} />
                    <input className="input" placeholder="Username" value={username} onChange={(e) => setUsername(e.target.value)} />
                    <input className="input" type="password" placeholder="Password" value={password} onChange={(e) => setPassword(e.target.value)} />
                  </div>
                )}
                <button className="btn btn-primary" type="submit" disabled={busy}>
                  {busy ? 'Connecting...' : 'Connect & Discover Tables'}
                </button>
                {discoveredTables.length > 0 && (
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 4 }}>
                    {discoveredTables.map((t) => (
                      <button key={t} type="button" className="btn btn-secondary" style={{ fontSize: 12 }} disabled={busy} onClick={() => handleIngestTable(t)}>
                        + Ingest "{t}"
                      </button>
                    ))}
                  </div>
                )}
              </form>
            )}
          </div>
        </div>
      )}
    </>
  );
}

