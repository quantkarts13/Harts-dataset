import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeft, Sparkles } from 'lucide-react';
import { useToast } from '../../components/ui/ToastProvider';

function PublicShell({ title, subtitle, children }: { title: string; subtitle: string; children: React.ReactNode }) {
  return (
    <div style={{ minHeight: '100vh', background: '#f4f6fc' }}>
      <header style={{ background: '#16133a', color: '#fff', padding: '16px 24px' }}>
        <div className="landing-container" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <Link to="/" className="landing-brand">
            <span className="landing-brand-icon"><Sparkles size={16} /></span>
            <span>H&amp;R Agent Orchestrator</span>
          </Link>
          <div style={{ display: 'flex', gap: 12 }}>
            <Link to="/" className="btn-hero-outline" style={{ padding: '7px 14px', fontSize: 13 }}><ArrowLeft size={14} /> Home</Link>
            <Link to="/register" className="landing-signin-btn" style={{ padding: '7px 16px', fontSize: 13 }}>Start Free Trial</Link>
          </div>
        </div>
      </header>
      <main className="landing-container" style={{ padding: '36px 24px' }}>
        <h1 style={{ margin: '0 0 8px', fontSize: 32, fontWeight: 800 }}>{title}</h1>
        <p style={{ margin: '0 0 24px', color: '#646a86', fontSize: 15 }}>{subtitle}</p>
        {children}
      </main>
    </div>
  );
}

export function FeaturesPublicPage() {
  return (
    <PublicShell title="Product Features" subtitle="Everything marketing teams need to investigate evidence and allocate budgets safely.">
      <div className="grid grid-3">
        {[
          ['H&R AI Assistant', 'Conversational workspace that understands natural-language requirements, asks clarification questions when needed, and streams real backend execution steps.'],
          ['Deterministic Decision Engine', 'Preserved financial, scope, ad-limit, and secondary-guardrail engine ensuring zero fabricated numbers or budget overruns.'],
          ['Creative Intelligence', 'Upload images, videos, and assets with real Pillow tone & dimension inspection and brand/CTA checks.'],
          ['Evidence Explorer', 'Browse verified evidence records, ingest CSV/Excel performance spreadsheets, and trace every recommendation to source IDs.'],
          ['A/B Comparisons & Experiments', 'Compare ad variants side by side and design isolated experiments with cost-feasibility checks.'],
          ['Multi-Tenant RBAC & Approvals', 'Full organization isolation, 5 team roles, audit logs, and human-in-the-loop approval workflows.'],
        ].map(([t, d]) => (
          <div key={t} className="card">
            <h3 style={{ margin: '0 0 8px' }}>{t}</h3>
            <p style={{ margin: 0, fontSize: 13, color: '#646a86' }}>{d}</p>
          </div>
        ))}
      </div>
    </PublicShell>
  );
}

export function HowItWorksPublicPage() {
  return (
    <PublicShell title="How It Works" subtitle="End-to-end user-driven marketing operations workflow.">
      <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <p style={{ margin: 0 }}>1. <strong>Register &amp; Create Organization:</strong> Set up your company profile, industry, products, and brand guidelines.</p>
        <p style={{ margin: 0 }}>2. <strong>Connect Data or Upload Evidence:</strong> Create campaigns, upload CSV/Excel performance reports, and upload creative media.</p>
        <p style={{ margin: 0 }}>3. <strong>Interact with H&amp;R AI Assistant:</strong> State your goal in plain English or via structured forms. The assistant asks clarifying questions if critical details are missing.</p>
        <p style={{ margin: 0 }}>4. <strong>Autonomous Investigation &amp; Deterministic Calculation:</strong> Dynamic tools retrieve cutoff-safe evidence and run the deterministic engine.</p>
        <p style={{ margin: 0 }}>5. <strong>Approve &amp; Export:</strong> Authorized managers approve proposed budget allocations, audit logs record every action, and teams export CSV/PDF reports.</p>
      </div>
    </PublicShell>
  );
}

export function PricingPublicPage() {
  return (
    <PublicShell title="Pricing" subtitle="Simple plans that scale with your organization.">
      <div className="grid grid-3">
        <div className="card"><h3>Starter — $0/mo</h3><p>10 campaigns, 50 AI agent runs/month, CSV reports.</p><Link to="/register" className="btn btn-primary">Get Started</Link></div>
        <div className="card"><h3>Growth — $79/mo</h3><p>50 campaigns, 500 AI agent runs/month, Creative Intelligence, PDF reports.</p><Link to="/register" className="btn btn-primary">Start Growth</Link></div>
        <div className="card"><h3>Enterprise — $299/mo</h3><p>1,000 campaigns, 10,000 AI agent runs/month, custom integrations &amp; audit logs.</p><Link to="/register" className="btn btn-primary">Start Enterprise</Link></div>
      </div>
    </PublicShell>
  );
}

export function AboutPublicPage() {
  return (
    <PublicShell title="About H&R Agent Orchestrator" subtitle="Built around evidence-grounded, auditable marketing intelligence.">
      <div className="card">
        <p style={{ marginTop: 0 }}>
          H&amp;R Agent Orchestrator combines an agentic investigation loop with a strict deterministic budget-allocation engine.
          Unlike unconstrained chatbots that guess ROI numbers, every decision in H&amp;R Agent Orchestrator is backed by verifiable source records,
          date-cutoff enforcement, and explicit human approval gates.
        </p>
      </div>
    </PublicShell>
  );
}

export function ContactPublicPage() {
  const { notify } = useToast();
  const [form, setForm] = useState({ name: '', email: '', message: '' });

  function submit(e: React.FormEvent) {
    e.preventDefault();
    notify('Thank you! Your inquiry has been recorded.', 'success');
    setForm({ name: '', email: '', message: '' });
  }

  return (
    <PublicShell title="Contact Us" subtitle="Questions about enterprise onboarding or custom integrations? Send us a note.">
      <form className="card" onSubmit={submit} style={{ maxWidth: 540, display: 'flex', flexDirection: 'column', gap: 12 }}>
        <div className="field"><label>Name</label><input className="input" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
        <div className="field"><label>Email</label><input className="input" type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></div>
        <div className="field"><label>Message</label><textarea className="textarea" required value={form.message} onChange={(e) => setForm({ ...form, message: e.target.value })} /></div>
        <button className="btn btn-primary" type="submit">Send Message</button>
      </form>
    </PublicShell>
  );
}

export function LegalPublicPage({ mode }: { mode: 'terms' | 'privacy' }) {
  return (
    <PublicShell
      title={mode === 'terms' ? 'Terms of Service' : 'Privacy Policy'}
      subtitle="H&R Agent Orchestrator B2B SaaS Platform Policies"
    >
      <div className="card" style={{ fontSize: 14, color: '#334155' }}>
        {mode === 'terms' ? (
          <p>
            Organizations retain full ownership of uploaded campaign data, creative assets, and generated reports.
            All budget recommendations require explicit authorization by an organization manager, admin, or owner before execution.
          </p>
        ) : (
          <p>
            Organization records are strictly tenant-isolated at the database and API authorization layers.
            Passwords are hashed with bcrypt, refresh tokens are rotated and stored hashed, and uploaded files are scoped to your organization directory.
          </p>
        )}
      </div>
    </PublicShell>
  );
}

