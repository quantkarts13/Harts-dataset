import React, { useEffect, useState } from 'react';
import { CheckCircle2, Database, Download, GitBranch, Play, XCircle } from 'lucide-react';
import { hartsConverterApi } from '../../services/saasApi';
import { useToast } from '../ui/ToastProvider';

export function HartsConverterPanel({ datasetId }: { datasetId: string }) {
  const { notify } = useToast();
  const [proposals, setProposals] = useState<any[]>([]);
  const [materializations, setMaterializations] = useState<any[]>([]);
  const [forceSingle, setForceSingle] = useState(false);
  const [targetType, setTargetType] = useState<'postgresql' | 'sqlite'>('postgresql');
  const [targetUrl, setTargetUrl] = useState('postgresql+psycopg2://harts:password@localhost:5432/harts_dataset');
  const [targetSchema, setTargetSchema] = useState('public');
  const [busy, setBusy] = useState(false);

  async function load() {
    if (!datasetId) return;
    try {
      const [pRes, mRes] = await Promise.all([
        hartsConverterApi.proposals(datasetId),
        hartsConverterApi.materializations(),
      ]);
      setProposals(pRes.proposals || []);
      setMaterializations(mRes.materializations || []);
    } catch (err: any) {
      notify(err.message || 'Failed to load relational proposals', 'error');
    }
  }

  useEffect(() => {
    load();
  }, [datasetId]);

  async function handleAnalyze() {
    setBusy(true);
    try {
      const p = await hartsConverterApi.analyzeSchema(datasetId, forceSingle);
      notify(`Schema analyzed: ${p.mode} (${p.tables.length} table(s))`, 'success');
      load();
    } catch (err: any) {
      notify(err.message || 'Schema analysis failed', 'error');
    } finally {
      setBusy(false);
    }
  }

  async function handleRelDecision(proposalId: string, relId: string, confirm: boolean) {
    try {
      await hartsConverterApi.updateRelationships(proposalId, confirm ? [relId] : [], confirm ? [] : [relId]);
      notify(confirm ? 'Foreign key confirmed' : 'Relationship rejected', 'success');
      load();
    } catch (err: any) {
      notify(err.message || 'Update failed', 'error');
    }
  }

  async function handleApprove(proposalId: string) {
    try {
      await hartsConverterApi.approveProposal(proposalId);
      notify('Relational schema proposal approved', 'success');
      load();
    } catch (err: any) {
      notify(err.message || 'Approval failed', 'error');
    }
  }

  async function handleMaterialize(proposalId: string) {
    setBusy(true);
    try {
      const res = await hartsConverterApi.materialize(proposalId, {
        target_type: targetType,
        target_url: targetUrl,
        target_schema: targetType === 'postgresql' ? targetSchema : undefined,
      });
      notify(
        res.status === 'committed'
          ? `Committed to ${res.target_type}: ${JSON.stringify(res.table_row_counts)} (${res.rejected_count} rejected)`
          : `Rolled back: ${res.error}`,
        res.status === 'committed' ? 'success' : 'error'
      );
      load();
    } catch (err: any) {
      notify(err.message || 'Materialization failed', 'error');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ display: 'grid', gap: 16 }}>
      <div className="card" style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center' }}>
        <button className="btn btn-primary" disabled={!datasetId || busy} onClick={handleAnalyze}>
          <GitBranch size={14} /> Infer Relational Schema &amp; Keys
        </button>
        <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
          <input type="checkbox" checked={forceSingle} onChange={(e) => setForceSingle(e.target.checked)} />
          Force single table (skip normalization)
        </label>
      </div>

      {proposals.map((p) => (
        <div className="card" key={p.id} style={{ display: 'grid', gap: 12 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
            <div>
              <strong>Proposal {p.id.slice(0, 8)}</strong> <span className="badge">{p.mode}</span>{' '}
              <span className="badge">{p.status}</span> · hash: {p.plan_hash.slice(0, 10)}
              <div style={{ fontSize: 12, color: 'var(--muted)', marginTop: 4 }}>{p.rationale}</div>
            </div>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              <button className="btn btn-secondary" onClick={() => hartsConverterApi.exportSql(p.id, 'postgresql', `${p.id.slice(0, 8)}_pg.sql`)}>
                <Download size={13} /> PostgreSQL .sql
              </button>
              <button className="btn btn-secondary" onClick={() => hartsConverterApi.exportSql(p.id, 'sqlite', `${p.id.slice(0, 8)}_sqlite.sql`)}>
                <Download size={13} /> SQLite .sql
              </button>
              <button className="btn btn-secondary" onClick={() => hartsConverterApi.exportMongo(p.id, `${p.id.slice(0, 8)}_mongodb.json`)}>
                <Download size={13} /> MongoDB .json
              </button>
              {p.status === 'draft' && (
                <button className="btn btn-primary" onClick={() => handleApprove(p.id)}>
                  <CheckCircle2 size={13} /> Approve Schema
                </button>
              )}
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 10 }}>
            {(p.tables || []).map((t: any) => (
              <div key={t.table_name} style={{ padding: 10, border: '1px solid var(--border)', borderRadius: 8, fontSize: 12 }}>
                <strong>{t.table_name}</strong> <span className="badge">{t.role}</span> · ~{t.estimated_rows} rows
                <div style={{ marginTop: 6, display: 'grid', gap: 2 }}>
                  {(t.columns || []).map((c: any) => (
                    <div key={c.sql_name}>
                      {c.is_pk ? '🔑 ' : c.is_fk ? '🔗 ' : ''}{c.sql_name}: <code>{c.pg_type}</code>
                      {!c.nullable ? ' NOT NULL' : ''}
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>

          {(p.relationships || []).length > 0 && (
            <div style={{ display: 'grid', gap: 6 }}>
              <strong style={{ fontSize: 13 }}>Relationships (Only user-confirmed FKs emit FOREIGN KEY DDL)</strong>
              {p.relationships.map((r: any) => (
                <div key={r.id} style={{ padding: 8, border: '1px solid var(--border)', borderRadius: 8, fontSize: 12, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                  <span>
                    {r.parent_table}.{r.parent_column} → {r.child_table}.{r.child_column} ({r.cardinality}, conf {(r.confidence * 100).toFixed(0)}%){' '}
                    <span className="badge">{r.origin}</span>
                  </span>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <button className="btn btn-primary" style={{ fontSize: 11, padding: '2px 8px' }} onClick={() => handleRelDecision(p.id, r.id, true)}>
                      <CheckCircle2 size={12} /> Confirm FK
                    </button>
                    <button className="btn btn-secondary" style={{ fontSize: 11, padding: '2px 8px' }} onClick={() => handleRelDecision(p.id, r.id, false)}>
                      <XCircle size={12} /> Reject
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}

          <pre style={{ background: 'rgba(15,23,42,0.06)', padding: 10, borderRadius: 8, overflowX: 'auto', fontSize: 11, margin: 0 }}>
            {p.ddl_sql}
          </pre>

          {p.status === 'approved' && (
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
              <select className="input" value={targetType} onChange={(e) => {
                const v = e.target.value as 'postgresql' | 'sqlite';
                setTargetType(v);
                setTargetUrl(v === 'sqlite' ? 'sqlite:///./converted_output.sqlite' : 'postgresql+psycopg2://harts:password@localhost:5432/harts_dataset');
              }}>
                <option value="postgresql">PostgreSQL</option>
                <option value="sqlite">SQLite (Local .sqlite)</option>
              </select>
              <input className="input" style={{ minWidth: 280 }} value={targetUrl} onChange={(e) => setTargetUrl(e.target.value)} />
              {targetType === 'postgresql' && (
                <input className="input" style={{ width: 120 }} value={targetSchema} onChange={(e) => setTargetSchema(e.target.value)} placeholder="schema" />
              )}
              <button className="btn btn-primary" disabled={busy} onClick={() => handleMaterialize(p.id)}>
                <Database size={14} /> <Play size={12} /> Materialize Transactionally
              </button>
            </div>
          )}
        </div>
      ))}

      {materializations.length > 0 && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Materialization History ({materializations.length})</h3>
          {materializations.map((m) => (
            <div key={m.id} style={{ fontSize: 12, padding: 6, borderBottom: '1px solid var(--border)' }}>
              <strong>{m.target_type}</strong> <span className="badge">{m.status}</span> · counts: {JSON.stringify(m.table_row_counts)} · rejected: {m.rejected_count}
              {m.error ? ` · error: ${m.error}` : ''}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
