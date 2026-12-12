import React, { useEffect, useState } from 'react';
import { Trash2, UserPlus } from 'lucide-react';
import { saasApi } from '../../services/saasApi';
import { StatusBadge } from '../../components/StatusBadge';
import { useToast } from '../../components/ui/ToastProvider';
import { useAuth } from '../../contexts/AuthContext';

export function TeamPage() {
  const { notify } = useToast();
  const { hasPermission } = useAuth();
  const [members, setMembers] = useState<any[]>([]);
  const [logs, setLogs] = useState<any[]>([]);
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteRole, setInviteRole] = useState('analyst');
  const [acceptToken, setAcceptToken] = useState('');

  async function load() {
    try {
      const [mRes, lRes] = await Promise.all([saasApi.team(), saasApi.auditLogs()]);
      setMembers(mRes.members || []);
      setLogs(lRes.logs || []);
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function invite(e: React.FormEvent) {
    e.preventDefault();
    try {
      const res = await saasApi.inviteMember({ email: inviteEmail, role: inviteRole });
      notify(
        res.dev_invite_token
          ? `Invited ${inviteEmail}! Dev invite token: ${res.dev_invite_token}`
          : `Invitation sent to ${inviteEmail}.`,
        'success'
      );
      setInviteEmail('');
      load();
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  async function acceptInvite(e: React.FormEvent) {
    e.preventDefault();
    try {
      await saasApi.acceptInvite(acceptToken);
      notify('Invitation accepted!', 'success');
      setAcceptToken('');
      load();
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  async function changeRole(id: string, role: string) {
    try {
      await saasApi.updateMemberRole(id, role);
      notify('Role updated.', 'success');
      load();
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  async function remove(id: string) {
    try {
      await saasApi.removeMember(id);
      notify('Member removed.', 'info');
      load();
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Team Management &amp; Audit Logs</h1>
          <p className="page-subtitle">Invite employees, assign role-based permissions, and review administrative actions.</p>
        </div>
      </div>

      {hasPermission('team:manage') && (
        <form className="card" onSubmit={invite}>
          <h3 className="card-title">Invite Team Member</h3>
          <div className="form-grid">
            <input className="input" type="email" required placeholder="colleague@company.com" value={inviteEmail} onChange={(e) => setInviteEmail(e.target.value)} />
            <select className="select" value={inviteRole} onChange={(e) => setInviteRole(e.target.value)}>
              <option value="admin">Administrator</option>
              <option value="manager">Marketing Manager</option>
              <option value="analyst">Analyst</option>
              <option value="viewer">Viewer</option>
            </select>
            <button className="btn btn-primary" type="submit"><UserPlus size={14} /> Send Invite</button>
          </div>
        </form>
      )}

      <form className="card" onSubmit={acceptInvite}>
        <h3 className="card-title">Accept Organization Invitation</h3>
        <div style={{ display: 'flex', gap: 10 }}>
          <input className="input" placeholder="Paste invitation token..." value={acceptToken} onChange={(e) => setAcceptToken(e.target.value)} />
          <button className="btn" type="submit">Join Organization</button>
        </div>
      </form>

      <div className="card">
        <h3 className="card-title">Organization Members ({members.length})</h3>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th>Actions</th></tr></thead>
            <tbody>
              {members.map((m) => (
                <tr key={m.id}>
                  <td><strong>{m.full_name}</strong></td>
                  <td>{m.email}</td>
                  <td>
                    {hasPermission('team:manage') && m.role !== 'owner' ? (
                      <select className="select" style={{ width: 150 }} value={m.role} onChange={(e) => changeRole(m.id, e.target.value)}>
                        <option value="admin">admin</option>
                        <option value="manager">manager</option>
                        <option value="analyst">analyst</option>
                        <option value="viewer">viewer</option>
                      </select>
                    ) : (
                      <StatusBadge status="info" label={m.role} />
                    )}
                  </td>
                  <td><StatusBadge status={m.status === 'active' ? 'completed' : 'pending'} label={m.status} /></td>
                  <td>
                    {hasPermission('team:manage') && m.role !== 'owner' && (
                      <button className="btn" style={{ padding: '4px 8px' }} onClick={() => remove(m.id)}><Trash2 size={13} /></button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <h3 className="card-title">Security &amp; Administrative Audit Log ({logs.length})</h3>
        <div className="table-wrap" style={{ maxHeight: 280 }}>
          <table>
            <thead><tr><th>Action</th><th>Resource</th><th>Details</th><th>Timestamp</th></tr></thead>
            <tbody>
              {logs.map((l) => (
                <tr key={l.id}>
                  <td className="mono">{l.action}</td>
                  <td>{l.resource_type}</td>
                  <td className="mono">{JSON.stringify(l.details)}</td>
                  <td>{new Date(l.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}

