import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowRight,
  CheckCircle2,
  Database,
  DollarSign,
  FlaskConical,
  Lightbulb,
  Play,
  Sparkles,
  Trophy,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { StatCard } from '../components/StatCard';
import { StatusBadge } from '../components/StatusBadge';
import { api } from '../services/api';

function HeroMascotIllustration() {
  return (
    <svg viewBox="0 0 280 180" style={{ width: '100%', maxWidth: 260, display: 'block', marginLeft: 'auto' }} aria-hidden="true">
      <defs>
        <linearGradient id="botGrad" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#8b5cf6" />
          <stop offset="100%" stopColor="#4f46e5" />
        </linearGradient>
      </defs>
      <rect x="16" y="22" width="58" height="44" rx="10" fill="#ffffff" stroke="#dbeafe" />
      <rect x="26" y="42" width="7" height="14" rx="2" fill="#6366f1" />
      <rect x="38" y="34" width="7" height="22" rx="2" fill="#8b5cf6" />
      <rect x="50" y="29" width="7" height="27" rx="2" fill="#38bdf8" />

      <circle cx="232" cy="48" r="24" fill="#ffffff" stroke="#dbeafe" />
      <circle cx="232" cy="48" r="14" fill="none" stroke="#6d4aff" strokeWidth="3" />
      <circle cx="232" cy="48" r="5" fill="#ec4899" />

      <rect x="202" y="102" width="60" height="44" rx="10" fill="#ffffff" stroke="#e0e7ff" />
      <path d="M212 134 L226 118 L238 128 L252 112" fill="none" stroke="#6d4aff" strokeWidth="3" strokeLinecap="round" />

      <line x1="140" y1="18" x2="140" y2="30" stroke="#7c3aed" strokeWidth="4" strokeLinecap="round" />
      <circle cx="140" cy="14" r="5" fill="#38bdf8" />
      <rect x="104" y="30" width="72" height="56" rx="24" fill="#ffffff" stroke="#c7d2fe" strokeWidth="3" />
      <rect x="116" y="44" width="48" height="28" rx="12" fill="#1e1b4b" />
      <circle cx="131" cy="58" r="4" fill="#38bdf8" />
      <circle cx="149" cy="58" r="4" fill="#38bdf8" />
      <rect x="110" y="92" width="60" height="52" rx="18" fill="url(#botGrad)" />
      <text x="140" y="123" textAnchor="middle" fill="#ffffff" fontSize="13" fontWeight="800">KARTS</text>
    </svg>
  );
}

export function DashboardPage({ health, onRefreshHealth }) {
  const [data, setData] = useState(null);
  const [perf, setPerf] = useState(null);
  const [runs, setRuns] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  async function load() {
    setLoading(true);
    setError('');
    try {
      const [dash, perfRes, runsRes] = await Promise.all([
        api.dashboard(),
        api.performance(),
        api.agentRuns(6),
      ]);
      setData(dash);
      setPerf(perfRes);
      setRuns(runsRes.runs || []);
      onRefreshHealth?.();
    } catch (err) {
      setError(err.message || 'Failed to load dashboard data.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  if (loading && !data) return <div className="card">Loading karts marketing dashboard...</div>;
  if (error) return <div className="alert alert-error">Error: {error}</div>;
  if (!data) return null;

  const monthlyTrend = (perf?.by_month || []).slice(-8);

  return (
    <>
      {/* 2ND PHOTO STYLE WELCOME HERO BANNER */}
      <section className="welcome-banner">
        <div>
          <h1 className="welcome-title">
            Welcome to <br />
            <span>karts marketing</span>
          </h1>
          <p className="welcome-sub">
            Intelligent agent-powered decision engine for marketing allocation, creative inspection, and A/B test optimization across {data.unique_campaigns} client campaigns.
          </p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
            <Link to="/analysis" className="btn btn-primary">
              <span>Run New Analysis</span>
              <ArrowRight size={15} />
            </Link>
            <Link to="/performance" className="btn">
              View Results
            </Link>
            <button className="btn" onClick={load}>Refresh</button>
          </div>
        </div>
        <HeroMascotIllustration />
      </section>

      {/* 4 KPI CARDS */}
      <div className="grid grid-4">
        <StatCard
          label="Total Requests"
          value={data.total_requests}
          hint={`${data.processed_requests} processed across ${data.unique_campaigns} campaigns`}
          icon={<Database size={20} />}
          iconBg="#ede9fe"
          iconColor="#6d4aff"
        />
        <StatCard
          label="Evaluator PASS"
          value={`${data.evaluation?.passed ?? 0}/${data.evaluation?.total_cases ?? 500}`}
          hint={`Reference matches: ${data.evaluation?.reference_match || '-'} · Priced: ${data.evaluation?.priced_test_match || '-'}`}
          icon={<CheckCircle2 size={20} />}
          iconBg="#dcfce7"
          iconColor="#16a34a"
        />
        <StatCard
          label="Allocated Budget"
          value={`$${data.total_allocated_budget_usd.toLocaleString()}`}
          hint={`of $${data.total_requested_budget_usd.toLocaleString()} requested (${data.allocated_cases} funded)`}
          icon={<DollarSign size={20} />}
          iconBg="#dbeafe"
          iconColor="#2563eb"
        />
        <StatCard
          label="Agent Executions"
          value={data.agent_executions_count}
          hint={`ML Advisory: ${data.ml_status?.available ? data.ml_status.selected_model : 'N/A'}`}
          icon={<Sparkles size={20} />}
          iconBg="#fef3c7"
          iconColor="#d97706"
        />
      </div>

      {/* PERFORMANCE CHART + QUICK ACTIONS + RECENT ACTIVITY */}
      <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))' }}>
        <div className="card" style={{ gridColumn: 'span 1' }}>
          <div className="card-title">
            <span>Performance Overview (Monthly)</span>
            <Link to="/performance" style={{ fontSize: 12 }}>Full Analytics →</Link>
          </div>
          <div style={{ width: '100%', height: 230 }}>
            <ResponsiveContainer>
              <AreaChart data={monthlyTrend}>
                <defs>
                  <linearGradient id="spendFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#6d4aff" stopOpacity={0.28} />
                    <stop offset="95%" stopColor="#6d4aff" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#e5e9f5" />
                <XAxis dataKey="month" stroke="#646a86" fontSize={11} />
                <YAxis stroke="#646a86" fontSize={11} />
                <Tooltip contentStyle={{ background: '#ffffff', border: '1px solid #e5e9f5', borderRadius: 10 }} />
                <Area type="monotone" dataKey="spend_usd" name="Spend ($)" stroke="#6d4aff" strokeWidth={2.5} fill="url(#spendFill)" />
                <Area type="monotone" dataKey="confirmed_outcomes" name="Outcomes" stroke="#3b82f6" strokeWidth={2} fill="transparent" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card">
          <h2 className="card-title">Quick Actions</h2>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <Link to="/analysis" className="quick-action-tile featured">
              <Play size={18} />
              <div>
                <div style={{ fontWeight: 700 }}>Run Agent</div>
                <div style={{ fontSize: 12, opacity: 0.88 }}>Start a new campaign investigation</div>
              </div>
            </Link>
            <Link to="/evaluation" className="quick-action-tile">
              <CheckCircle2 size={18} color="#2563eb" />
              <div>
                <div style={{ fontWeight: 700 }}>View Evaluation</div>
                <div style={{ fontSize: 12, color: '#646a86' }}>Inspect 500-case verdicts &amp; ML metrics</div>
              </div>
            </Link>
            <Link to="/experiments" className="quick-action-tile">
              <FlaskConical size={18} color="#16a34a" />
              <div>
                <div style={{ fontWeight: 700 }}>Compare Strategies</div>
                <div style={{ fontSize: 12, color: '#646a86' }}>Analyze A/B evidence &amp; test budgets</div>
              </div>
            </Link>
          </div>
        </div>

        <div className="card">
          <div className="card-title">
            <span>Recent Activity</span>
            <Link to="/activity" style={{ fontSize: 12 }}>View All →</Link>
          </div>
          {runs.length === 0 ? (
            <div className="alert alert-info">
              No interactive agent runs yet. Click <strong>Run Agent</strong> to investigate a campaign.
            </div>
          ) : (
            <div className="timeline">
              {runs.map((r) => (
                <div key={r.run_id} className="timeline-step">
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: 6 }}>
                    <Link to={`/activity?runId=${r.run_id}`} style={{ fontWeight: 700, fontSize: 13 }}>
                      {r.case_id} ({r.campaign_id})
                    </Link>
                    <StatusBadge status={r.status} />
                  </div>
                  <div style={{ fontSize: 12, color: '#646a86' }}>
                    {r.tool_calls_count} tools · {r.duration_ms} ms · {r.operating_mode}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* BOTTOM PRO TIPS & READY BANNER (2nd Photo Bottom Row) */}
      <div className="grid grid-2">
        <div className="pro-tip-bar">
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <div className="stat-icon-circle" style={{ background: '#dcfce7', color: '#16a34a', width: 40, height: 40 }}>
              <Lightbulb size={18} />
            </div>
            <div>
              <div style={{ fontWeight: 700, fontSize: 14 }}>Pro Tips</div>
              <div style={{ fontSize: 12, color: '#646a86' }}>
                Verify as_of cutoffs, secondary metric limits, and signed contribution evidence before funding.
              </div>
            </div>
          </div>
          <Link to="/evaluation" className="btn">Learn More →</Link>
        </div>

        <div className="status-banner-purple">
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <Trophy size={24} color="#fbbf24" />
            <div>
              <div style={{ fontWeight: 800, fontSize: 15 }}>You&apos;re all set!</div>
              <div style={{ fontSize: 12, color: '#e0e7ff' }}>
                Backend {health?.status === 'ok' ? 'connected' : 'checking'} · Mode: {data.operating_mode}
              </div>
            </div>
          </div>
          <Link to="/settings" className="btn" style={{ background: 'rgba(255,255,255,0.16)', color: '#fff', borderColor: 'rgba(255,255,255,0.28)' }}>
            Configure
          </Link>
        </div>
      </div>
    </>
  );
}
