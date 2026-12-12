import React, { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Sparkles } from 'lucide-react';
import { useAuth } from '../../contexts/AuthContext';
import { saasApi } from '../../services/saasApi';
import { useToast } from '../../components/ui/ToastProvider';

function AuthShell({ title, subtitle, children }: { title: string; subtitle: string; children: React.ReactNode }) {
  return (
    <div style={{ minHeight: '100vh', background: 'linear-gradient(135deg, #16133a 0%, #2b1e70 55%, #f4f6fc 55.1%)', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 20 }}>
      <div className="card" style={{ width: '100%', maxWidth: 460, padding: 30, boxShadow: '0 20px 50px rgba(15, 23, 42, 0.22)' }}>
        <Link to="/" style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontWeight: 800, color: '#16162d', marginBottom: 16 }}>
          <span className="landing-brand-icon" style={{ width: 30, height: 30, borderRadius: 8 }}>
            <Sparkles size={15} />
          </span>
          <span>H&amp;R Agent Orchestrator</span>
        </Link>
        <h1 style={{ margin: '0 0 6px', fontSize: 24, fontWeight: 800 }}>{title}</h1>
        <p style={{ margin: '0 0 20px', fontSize: 13, color: '#646a86' }}>{subtitle}</p>
        {children}
      </div>
    </div>
  );
}

export function LoginPage() {
  const { login } = useAuth();
  const { notify } = useToast();
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError('');
    try {
      await login(email, password);
      notify('Signed in successfully.', 'success');
      navigate('/app/dashboard');
    } catch (err: any) {
      setError(err.message || 'Login failed');
    } finally {
      setLoading(false);
    }
  }

  return (
    <AuthShell title="Sign In" subtitle="Access your organization's AI marketing decision workspace.">
      {error && <div className="alert alert-error" style={{ marginBottom: 12 }}>{error}</div>}
      <form onSubmit={onSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <div className="field">
          <label>Work Email</label>
          <input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" />
        </div>
        <div className="field">
          <label>Password</label>
          <input className="input" type="password" required value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" />
        </div>
        <button className="btn btn-primary" type="submit" disabled={loading} style={{ marginTop: 6 }}>
          {loading ? 'Signing in...' : 'Sign In'}
        </button>
      </form>
      <div style={{ marginTop: 16, display: 'flex', justifyContent: 'space-between', fontSize: 13 }}>
        <Link to="/forgot-password">Forgot password?</Link>
        <Link to="/register">Create organization account →</Link>
      </div>
    </AuthShell>
  );
}

export function RegisterPage() {
  const { register } = useAuth();
  const { notify } = useToast();
  const navigate = useNavigate();
  const [form, setForm] = useState({
    full_name: '',
    email: '',
    password: '',
    organization_name: '',
    industry: 'E-commerce & Retail',
    seed_demo_campaigns: true,
  });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError('');
    try {
      const res = await register(form);
      if (res.dev_verification_token) {
        notify(`Workspace created! Dev verification token: ${res.dev_verification_token}`, 'info');
      } else {
        notify('Organization created! Welcome to H&R Agent Orchestrator.', 'success');
      }
      navigate('/app/dashboard');
    } catch (err: any) {
      setError(err.message || 'Registration failed');
    } finally {
      setLoading(false);
    }
  }

  return (
    <AuthShell title="Start Free Trial" subtitle="Create your organization workspace and invite your marketing team.">
      {error && <div className="alert alert-error" style={{ marginBottom: 12 }}>{error}</div>}
      <form onSubmit={onSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <div className="field">
          <label>Full Name</label>
          <input className="input" required value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
        </div>
        <div className="field">
          <label>Work Email</label>
          <input className="input" type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
        </div>
        <div className="field">
          <label>Organization Name</label>
          <input className="input" required value={form.organization_name} onChange={(e) => setForm({ ...form, organization_name: e.target.value })} placeholder="Acme Growth Agency" />
        </div>
        <div className="field">
          <label>Industry</label>
          <input className="input" value={form.industry} onChange={(e) => setForm({ ...form, industry: e.target.value })} />
        </div>
        <div className="field">
          <label>Password (min 8 chars)</label>
          <input className="input" type="password" minLength={8} required value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
        </div>
        <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12, color: '#475569' }}>
          <input type="checkbox" checked={form.seed_demo_campaigns} onChange={(e) => setForm({ ...form, seed_demo_campaigns: e.target.checked })} />
          Seed 2 starter campaigns linked to verified archive datasets
        </label>
        <button className="btn btn-primary" type="submit" disabled={loading}>
          {loading ? 'Creating workspace...' : 'Create Organization & Start'}
        </button>
      </form>
      <div style={{ marginTop: 14, fontSize: 13 }}>
        Already have an account? <Link to="/login">Sign in</Link>
      </div>
    </AuthShell>
  );
}

export function ForgotPasswordPage() {
  const [email, setEmail] = useState('');
  const [result, setResult] = useState<any>(null);
  const [error, setError] = useState('');

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    try {
      const res = await saasApi.forgotPassword(email);
      setResult(res);
    } catch (err: any) {
      setError(err.message);
    }
  }

  return (
    <AuthShell title="Reset Password" subtitle="Request a password reset token for your account.">
      {error && <div className="alert alert-error">{error}</div>}
      {result && (
        <div className="alert alert-info" style={{ marginBottom: 12 }}>
          <div>{result.message}</div>
          {result.dev_reset_token && (
            <div className="mono" style={{ marginTop: 6 }}>
              Dev Reset Token: <strong>{result.dev_reset_token}</strong>{' '}
              <Link to={`/reset-password?token=${encodeURIComponent(result.dev_reset_token)}`}>Reset Now →</Link>
            </div>
          )}
        </div>
      )}
      <form onSubmit={onSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <div className="field">
          <label>Account Email</label>
          <input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </div>
        <button className="btn btn-primary" type="submit">Send Reset Instructions</button>
      </form>
      <div style={{ marginTop: 14, fontSize: 13 }}><Link to="/login">Back to Sign In</Link></div>
    </AuthShell>
  );
}

export function ResetPasswordPage() {
  const [params] = useSearchParams();
  const [token, setToken] = useState(params.get('token') || '');
  const [newPassword, setNewPassword] = useState('');
  const [done, setDone] = useState(false);
  const [error, setError] = useState('');

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    try {
      await saasApi.resetPassword({ token, new_password: newPassword });
      setDone(true);
    } catch (err: any) {
      setError(err.message);
    }
  }

  return (
    <AuthShell title="Set New Password" subtitle="Enter your reset token and choose a strong new password.">
      {error && <div className="alert alert-error">{error}</div>}
      {done ? (
        <div className="alert alert-info">
          Password updated! <Link to="/login">Sign in with your new password →</Link>
        </div>
      ) : (
        <form onSubmit={onSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div className="field">
            <label>Reset Token</label>
            <input className="input" required value={token} onChange={(e) => setToken(e.target.value)} />
          </div>
          <div className="field">
            <label>New Password</label>
            <input className="input" type="password" minLength={8} required value={newPassword} onChange={(e) => setNewPassword(e.target.value)} />
          </div>
          <button className="btn btn-primary" type="submit">Update Password</button>
        </form>
      )}
    </AuthShell>
  );
}

export function VerifyEmailPage() {
  const [params] = useSearchParams();
  const [token, setToken] = useState(params.get('token') || '');
  const [statusMsg, setStatusMsg] = useState('');
  const [error, setError] = useState('');

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    try {
      const res = await saasApi.verifyEmail(token);
      setStatusMsg(`Verified ${res.email} successfully.`);
    } catch (err: any) {
      setError(err.message);
    }
  }

  return (
    <AuthShell title="Verify Email" subtitle="Confirm your email address using the verification token.">
      {error && <div className="alert alert-error">{error}</div>}
      {statusMsg && <div className="alert alert-info">{statusMsg}</div>}
      <form onSubmit={onSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <div className="field">
          <label>Verification Token</label>
          <input className="input" required value={token} onChange={(e) => setToken(e.target.value)} />
        </div>
        <button className="btn btn-primary" type="submit">Verify Email</button>
      </form>
      <div style={{ marginTop: 14, fontSize: 13 }}><Link to="/app/dashboard">Go to Dashboard</Link></div>
    </AuthShell>
  );
}

