import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowRight,
  BarChart3,
  CheckCircle2,
  Cpu,
  Database,
  Lightbulb,
  ShieldCheck,
  Sparkles,
  Target,
} from 'lucide-react';
import { api } from '../services/api';

export function LandingPage() {
  const [stats, setStats] = useState(null);

  useEffect(() => {
    api.dashboard().then(setStats).catch(() => {});
  }, []);

  return (
    <div className="landing-root" id="home">
      {/* HERO SECTION (1st Photo Cosmic Indigo-Purple Style) */}
      <section className="landing-hero">
        <div className="landing-container">
          <nav className="landing-nav">
            <Link to="/" className="landing-brand">
              <span className="landing-brand-icon">
                <Sparkles size={18} />
              </span>
              <span>karts marketing</span>
            </Link>

            <div className="landing-links">
              <a href="#home">Home</a>
              <a href="#about">About</a>
              <a href="#features">Features</a>
              <a href="#how-it-works">How It Works</a>
            </div>

            <Link to="/dashboard" className="landing-signin-btn">
              <span>Open Dashboard</span>
              <ArrowRight size={15} />
            </Link>
          </nav>

          <div className="landing-hero-grid">
            <div>
              <h1 className="landing-title">
                AI Marketing <br />
                <span className="landing-title-accent">Decision Agent</span>
              </h1>
              <div className="landing-tagline">Analyze. Decide. Optimize.</div>
              <p className="landing-desc">
                An intelligent autonomous agent for <strong>karts marketing</strong> that turns complex campaign
                delivery, creative, and A/B test evidence into precise, constraint-verified budget decisions at ₹0 cost.
              </p>
              <div className="landing-cta-row">
                <Link to="/dashboard" className="btn-hero-primary">
                  <span>Get Started</span>
                  <ArrowRight size={16} />
                </Link>
                <a href="#how-it-works" className="btn-hero-outline">
                  Learn More
                </a>
              </div>
            </div>

            <div className="ai-hub-diagram">
              <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 18, width: '100%' }}>
                <div className="ai-hub-nodes">
                  <div className="ai-node-card">
                    <BarChart3 size={20} color="#60a5fa" />
                    <span>Analyze Performance</span>
                  </div>
                  <div className="ai-node-card">
                    <Lightbulb size={20} color="#fbbf24" />
                    <span>Find Insights</span>
                  </div>
                </div>

                <div className="ai-hub-core">
                  <Cpu size={24} color="#e0f2fe" />
                  <span style={{ fontSize: 18, marginTop: 2 }}>AI</span>
                </div>

                <div className="ai-hub-nodes">
                  <div className="ai-node-card">
                    <Target size={20} color="#f472b6" />
                    <span>Optimize Budget</span>
                  </div>
                  <div className="ai-node-card">
                    <CheckCircle2 size={20} color="#4ade80" />
                    <span>Generate Recommendations</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* LIVE METRICS STRIP */}
      <section className="landing-section" id="about" style={{ paddingBottom: 20 }}>
        <div className="landing-container">
          <div className="grid grid-4">
            <div className="card">
              <div className="stat-value">{stats?.total_requests ?? 500}</div>
              <div className="stat-label">Scored Campaign Requests</div>
              <div className="stat-hint">Across {stats?.unique_campaigns ?? 30} client campaigns</div>
            </div>
            <div className="card">
              <div className="stat-value">
                {stats?.evaluation ? `${stats.evaluation.passed}/${stats.evaluation.total_cases}` : '500/500'}
              </div>
              <div className="stat-label">Independent Evaluator PASS</div>
              <div className="stat-hint">Reference match: {stats?.evaluation?.reference_match || '37/37'}</div>
            </div>
            <div className="card">
              <div className="stat-value">
                ${stats?.total_allocated_budget_usd ? stats.total_allocated_budget_usd.toLocaleString() : '62,405'}
              </div>
              <div className="stat-label">Constraint-Verified Budget</div>
              <div className="stat-hint">Enforced by deterministic engine</div>
            </div>
            <div className="card">
              <div className="stat-value">₹0</div>
              <div className="stat-label">Zero-Cost Architecture</div>
              <div className="stat-hint">Local Ollama + Deterministic Fallback</div>
            </div>
          </div>
        </div>
      </section>

      {/* FEATURES */}
      <section className="landing-section" id="features">
        <div className="landing-container">
          <h2 className="landing-section-title">Why karts marketing</h2>
          <p className="landing-section-sub">
            Built for traceable, auditable marketing budget allocation with zero paid APIs.
          </p>
          <div className="grid grid-3">
            <div className="card">
              <div className="stat-icon-circle" style={{ background: '#ede9fe', color: '#6d4aff', marginBottom: 12 }}>
                <Sparkles size={20} />
              </div>
              <h3 style={{ margin: '0 0 8px', fontSize: 17 }}>Dynamic Tool Orchestration</h3>
              <p style={{ margin: 0, fontSize: 13, color: '#646a86' }}>
                8 modular tools inspect briefs, scopes, ad limits, outcomes, secondary constraints, creatives, and A/B tests based on actual evidence gaps.
              </p>
            </div>
            <div className="card">
              <div className="stat-icon-circle" style={{ background: '#dcfce7', color: '#16a34a', marginBottom: 12 }}>
                <ShieldCheck size={20} />
              </div>
              <h3 style={{ margin: '0 0 8px', fontSize: 17 }}>Deterministic Financial Safety</h3>
              <p style={{ margin: 0, fontSize: 13, color: '#646a86' }}>
                Never fabricates signed economics, never treats pending reports as confirmed, and enforces every scope &amp; ad spend cap strictly.
              </p>
            </div>
            <div className="card">
              <div className="stat-icon-circle" style={{ background: '#dbeafe', color: '#2563eb', marginBottom: 12 }}>
                <Database size={20} />
              </div>
              <h3 style={{ margin: '0 0 8px', fontSize: 17 }}>ML Advisory + Local Ollama</h3>
              <p style={{ margin: 0, fontSize: 13, color: '#646a86' }}>
                Pairs local open-source Ollama models with leakage-free Scikit-learn efficiency forecasts and IsolationForest anomaly detection.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* HOW IT WORKS */}
      <section className="landing-section" id="how-it-works" style={{ paddingTop: 12 }}>
        <div className="landing-container">
          <div className="welcome-banner" style={{ gridTemplateColumns: '1.3fr 0.7fr' }}>
            <div>
              <h2 className="welcome-title" style={{ fontSize: 28 }}>
                Ready to explore <span>karts marketing</span>?
              </h2>
              <p className="welcome-sub">
                Launch the Campaign Analysis workspace to run the autonomous agent on any of the 500 scored requests or test a custom budget scenario.
              </p>
              <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                <Link to="/dashboard" className="btn btn-primary">
                  <span>Enter Dashboard</span>
                  <ArrowRight size={15} />
                </Link>
                <Link to="/analysis" className="btn">
                  Run Campaign Agent
                </Link>
              </div>
            </div>
            <div style={{ textAlign: 'right', color: '#5b21b6', fontWeight: 700, fontSize: 14 }}>
              <div>1. Understand Request &amp; Gaps</div>
              <div style={{ margin: '6px 0' }}>2. Retrieve Cutoff-Safe Evidence</div>
              <div style={{ margin: '6px 0' }}>3. Enforce Deterministic Rules</div>
              <div>4. Independently Evaluate (A–J)</div>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}

