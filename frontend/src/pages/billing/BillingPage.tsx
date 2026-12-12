import React, { useEffect, useState } from 'react';
import { Check } from 'lucide-react';
import { saasApi } from '../../services/saasApi';
import { StatusBadge } from '../../components/StatusBadge';
import { useToast } from '../../components/ui/ToastProvider';
import { useAuth } from '../../contexts/AuthContext';

export function BillingPage() {
  const { notify } = useToast();
  const { hasPermission } = useAuth();
  const [plans, setPlans] = useState<any[]>([]);
  const [sub, setSub] = useState<any>(null);
  const [invoices, setInvoices] = useState<any[]>([]);

  async function load() {
    try {
      const [pRes, sRes, iRes] = await Promise.all([saasApi.plans(), saasApi.subscription(), saasApi.invoices()]);
      setPlans(pRes.plans || []);
      setSub(sRes);
      setInvoices(iRes.invoices || []);
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function switchPlan(planId: string) {
    try {
      await saasApi.subscribe(planId);
      notify(`Updated organization plan to ${planId}.`, 'success');
      load();
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  async function cancel() {
    try {
      await saasApi.cancelSubscription();
      notify('Subscription cancelled.', 'info');
      load();
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Subscription &amp; Billing</h1>
          <p className="page-subtitle">Manage your organization plan, monthly AI execution limits, and billing history.</p>
        </div>
      </div>

      {sub?.development_notice && <div className="alert alert-warning">{sub.development_notice}</div>}

      {sub && (
        <div className="card">
          <div className="card-title">
            <span>Current Plan: <strong style={{ textTransform: 'capitalize' }}>{sub.plan}</strong> (${sub.monthly_price_usd}/mo)</span>
            <StatusBadge status={sub.status} />
          </div>
          <div style={{ fontSize: 13, color: '#475569' }}>
            Agent Executions Used: <strong>{sub.agent_runs_used} / {sub.agent_runs_limit}</strong> · Campaign Limit: <strong>{sub.campaign_limit}</strong>
          </div>
          {hasPermission('billing:manage') && sub.status !== 'cancelled' && (
            <button className="btn" style={{ marginTop: 12 }} onClick={cancel}>Cancel Subscription</button>
          )}
        </div>
      )}

      <div className="grid grid-3">
        {plans.map((p) => (
          <div key={p.id} className="card" style={{ borderColor: sub?.plan === p.id ? '#6d4aff' : undefined }}>
            <h3 style={{ margin: '0 0 6px' }}>{p.name}</h3>
            <div style={{ fontSize: 28, fontWeight: 800, marginBottom: 12 }}>${p.monthly_price_usd}/mo</div>
            <ul style={{ listStyle: 'none', padding: 0, margin: '0 0 14px', fontSize: 13, display: 'flex', flexDirection: 'column', gap: 6 }}>
              {(p.features || []).map((f: string) => (
                <li key={f} style={{ display: 'flex', alignItems: 'center', gap: 6 }}><Check size={14} color="#16a34a" />{f}</li>
              ))}
            </ul>
            {hasPermission('billing:manage') && (
              <button
                className={`btn ${sub?.plan === p.id ? '' : 'btn-primary'}`}
                disabled={sub?.plan === p.id && sub?.status === 'active'}
                onClick={() => switchPlan(p.id)}
              >
                {sub?.plan === p.id && sub?.status === 'active' ? 'Current Plan' : `Select ${p.name}`}
              </button>
            )}
          </div>
        ))}
      </div>

      <div className="card">
        <h3 className="card-title">Billing History &amp; Invoices ({invoices.length})</h3>
        {invoices.length === 0 ? (
          <div style={{ fontSize: 13, color: '#646a86' }}>No invoices generated yet.</div>
        ) : (
          <table>
            <thead><tr><th>Period</th><th>Description</th><th>Amount</th><th>Status</th></tr></thead>
            <tbody>
              {invoices.map((inv) => (
                <tr key={inv.id}>
                  <td>{inv.period_label}</td>
                  <td>{inv.description}</td>
                  <td>${inv.amount_usd.toFixed(2)}</td>
                  <td><StatusBadge status={inv.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}

