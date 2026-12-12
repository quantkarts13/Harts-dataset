import React from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  ArrowRight,
  Bot,
  CheckCircle2,
  Database,
  DollarSign,
  FlaskConical,
  Layers,
  Megaphone,
  MessageSquareCode,
  ShieldAlert,
} from 'lucide-react';
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { StatCard } from '../../components/StatCard';
import { StatusBadge } from '../../components/StatusBadge';
import { saasApi } from '../../services/saasApi';
import { useAuth } from '../../contexts/AuthContext';

export function DashboardPage() {
  const { organization } = useAuth();
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['org-dashboard', organization?.id],
    queryFn: () => saasApi.dashboard(),
  });

  if (isLoading) return <div className="card">Loading organization dashboard...</div>;
  if (error) return <div className="alert alert-error">{(error as Error).message}</div>;
  if (!data) return null;

  const k = data.kpis || {};

  return (
    <>
      <section className="welcome-banner" style={{ gridTemplateColumns: '1fr' }}>
        <div>
          <h1 className="welcome-title">
            Welcome to <span>{organization?.name}</span>
          </h1>
          <p className="welcome-sub">
            Ask <strong>H&amp;R AI Assistant</strong> to investigate campaign evidence, optimize budget allocations, or review pending approvals.
          </p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
            <Link to="/app/assistant" className="btn btn-primary">
              <MessageSquareCode size={15} />
              <span>Open H&amp;R AI Assistant</span>
              <ArrowRight size={15} />
            </Link>
            <Link to="/app/campaigns" className="btn">Manage Campaigns</Link>
            <Link to="/app/harts/overview" className="btn">
              <Layers size={15} />
              <span>Harts Dataset &amp; Lakehouse</span>
            </Link>
            <Link to="/app/harts/ai-workspace" className="btn">
              <Bot size={15} />
              <span>Harts 21-Agent Workspace</span>
            </Link>
            <button className="btn" onClick={() => refetch()}>Refresh</button>
          </div>
        </div>
      </section>

      {k.pending_approvals > 0 && (
        <div className="alert alert-warning" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <ShieldAlert size={18} />
            <span><strong>{k.pending_approvals}</strong> agent-proposed budget action(s) await manager approval.</span>
          </div>
          <Link to="/app/agent" className="btn btn-primary" style={{ padding: '6px 14px' }}>Review Approvals →</Link>
        </div>
      )}

      <div className="grid grid-4">
        <StatCard
          label="Active Campaigns"
          value={`${k.active_campaigns ?? 0} / ${k.total_campaigns ?? 0}`}
          hint={`${k.experiments_count ?? 0} experiments · ${k.creatives_count ?? 0} creatives`}
          icon={<Megaphone size={20} />}
          iconBg="#ede9fe"
          iconColor="#6d4aff"
        />
        <StatCard
          label="Budget Allocated"
          value={`$${Number(k.budget_allocated_usd || 0).toLocaleString()}`}
          hint={`$${Number(k.budget_remaining_usd || 0).toLocaleString()} remaining of $${Number(k.budget_total_usd || 0).toLocaleString()}`}
          icon={<DollarSign size={20} />}
          iconBg="#dbeafe"
          iconColor="#2563eb"
        />
        <StatCard
          label="Completed Analyses"
          value={k.completed_analyses ?? 0}
          hint={`${k.total_tasks ?? 0} total agent tasks`}
          icon={<CheckCircle2 size={20} />}
          iconBg="#dcfce7"
          iconColor="#16a34a"
        />
        <StatCard
          label="Verified Evidence"
          value={`${k.verified_evidence_count ?? 0} / ${k.evidence_count ?? 0}`}
          hint="Organization evidence records"
          icon={<Database size={20} />}
          iconBg="#fef3c7"
          iconColor="#d97706"
        />
      </div>

      <div className="grid grid-2">
        <div className="card">
          <div className="card-title">
            <span>Campaign Budget vs Allocated (USD)</span>
            <Link to="/app/analytics" style={{ fontSize: 12 }}>Analytics &amp; Reports →</Link>
          </div>
          {(data.campaign_budget_chart || []).length === 0 ? (
            <div className="alert alert-info">Create an active campaign to visualize budget utilization.</div>
          ) : (
            <div style={{ width: '100%', height: 240 }}>
              <ResponsiveContainer>
                <BarChart data={data.campaign_budget_chart}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e5e9f5" />
                  <XAxis dataKey="name" stroke="#646a86" fontSize={11} />
                  <YAxis stroke="#646a86" fontSize={11} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="budget_usd" name="Total Budget ($)" fill="#cbd5e1" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="allocated_usd" name="Allocated ($)" fill="#6d4aff" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-title">
            <span>Latest Agent Recommendations</span>
            <Link to="/app/agent" style={{ fontSize: 12 }}>View All Tasks →</Link>
          </div>
          {(data.latest_recommendations || []).length === 0 ? (
            <div className="alert alert-info">No agent runs yet. Open H&amp;R AI Assistant to run your first analysis.</div>
          ) : (
            <div className="timeline">
              {data.latest_recommendations.map((rec: any) => (
                <div key={rec.task_id} className="timeline-step">
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                    <strong style={{ fontSize: 13 }}>{rec.task_type}</strong>
                    <StatusBadge status={rec.status} />
                  </div>
                  <div style={{ fontSize: 12, color: '#475569', marginTop: 2 }}>{rec.summary}</div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="grid grid-2">
        <div className="card">
          <h3 className="card-title">Quick Actions</h3>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
            <Link to="/app/assistant" className="btn btn-primary"><MessageSquareCode size={14} /> Ask H&amp;R AI</Link>
            <Link to="/app/campaigns" className="btn"><Megaphone size={14} /> New Campaign</Link>
            <Link to="/app/experiments" className="btn"><FlaskConical size={14} /> Compare Ads</Link>
          </div>
        </div>

        <div className="card">
          <h3 className="card-title">Recent Organization Activity</h3>
          {(data.recent_activities || []).length === 0 ? (
            <div style={{ fontSize: 13, color: '#646a86' }}>No recent audit events.</div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 12 }}>
              {data.recent_activities.map((a: any) => (
                <div key={a.id} style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span className="mono">{a.action}</span>
                  <span style={{ color: '#646a86' }}>{new Date(a.created_at).toLocaleString()}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </>
  );
}

