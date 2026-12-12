import React, { useEffect, useState } from 'react';
import { Check, RotateCcw, X, XCircle } from 'lucide-react';
import { saasApi } from '../../services/saasApi';
import { StatusBadge } from '../../components/StatusBadge';
import { useToast } from '../../components/ui/ToastProvider';
import { useAuth } from '../../contexts/AuthContext';
import type { AgentTaskItem, ApprovalItem } from '../../types/saas';

export function AgentTasksPage() {
  const { notify } = useToast();
  const { hasPermission } = useAuth();
  const [tasks, setTasks] = useState<AgentTaskItem[]>([]);
  const [approvals, setApprovals] = useState<ApprovalItem[]>([]);
  const [statusFilter, setStatusFilter] = useState('');

  async function load() {
    try {
      const [tRes, aRes] = await Promise.all([saasApi.tasks(statusFilter), saasApi.approvals()]);
      setTasks(tRes.tasks || []);
      setApprovals(aRes.approvals || []);
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  useEffect(() => {
    load();
  }, [statusFilter]);

  async function decide(id: string, decision: 'approved' | 'rejected') {
    try {
      await saasApi.decideApproval(id, { decision });
      notify(`Approval ${decision}.`, 'success');
      load();
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  async function retry(id: string) {
    try {
      await saasApi.retryTask(id);
      notify('Task retried.', 'success');
      load();
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  async function cancel(id: string) {
    try {
      await saasApi.cancelTask(id);
      notify('Task cancelled.', 'info');
      load();
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Agent Tasks &amp; Approval Queue</h1>
          <p className="page-subtitle">Monitor submitted, running, awaiting-approval, and completed tasks across your organization.</p>
        </div>
        <select className="select" style={{ width: 200 }} value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
          <option value="">All Task Statuses</option>
          <option value="awaiting_approval">Awaiting Approval</option>
          <option value="completed">Completed</option>
          <option value="failed">Failed</option>
          <option value="cancelled">Cancelled</option>
        </select>
      </div>

      <div className="card">
        <h2 className="card-title">Pending &amp; Reviewed Action Approvals ({approvals.length})</h2>
        {approvals.length === 0 ? (
          <div className="alert alert-info">No approval requests yet.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Action</th><th>Budget Impact</th><th>Status</th><th>Evidence</th><th>Decision</th></tr></thead>
              <tbody>
                {approvals.map((a) => (
                  <tr key={a.id}>
                    <td><strong>{a.title}</strong></td>
                    <td>${a.budget_impact_usd.toFixed(2)}</td>
                    <td><StatusBadge status={a.status} /></td>
                    <td>{a.supporting_evidence.length} citation(s)</td>
                    <td>
                      {a.status === 'pending' && hasPermission('agent:approve') ? (
                        <div style={{ display: 'flex', gap: 6 }}>
                          <button className="btn btn-primary" style={{ padding: '4px 10px', fontSize: 12 }} onClick={() => decide(a.id, 'approved')}><Check size={13} /> Approve</button>
                          <button className="btn" style={{ padding: '4px 10px', fontSize: 12 }} onClick={() => decide(a.id, 'rejected')}><X size={13} /> Reject</button>
                        </div>
                      ) : (
                        <span style={{ color: '#646a86', fontSize: 12 }}>{a.status}</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="card">
        <h2 className="card-title">Task Execution History ({tasks.length})</h2>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Task Type</th><th>Request</th><th>Mode</th><th>Tools</th><th>Status</th><th>Actions</th></tr></thead>
            <tbody>
              {tasks.map((t) => (
                <tr key={t.id}>
                  <td className="mono">{t.task_type}</td>
                  <td>{t.user_request}</td>
                  <td><StatusBadge status={t.operating_mode || 'deterministic'} /></td>
                  <td>{t.tools_selected.length}</td>
                  <td><StatusBadge status={t.status} /></td>
                  <td>
                    <div style={{ display: 'flex', gap: 6 }}>
                      {(t.status === 'failed' || t.status === 'cancelled') && (
                        <button className="btn" style={{ padding: '4px 10px', fontSize: 12 }} onClick={() => retry(t.id)}><RotateCcw size={12} /> Retry</button>
                      )}
                      {(t.status === 'queued' || t.status === 'running' || t.status === 'awaiting_approval') && (
                        <button className="btn" style={{ padding: '4px 10px', fontSize: 12 }} onClick={() => cancel(t.id)}><XCircle size={12} /> Cancel</button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}

