import React, { useState } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import {
  Activity,
  BarChart3,
  Bot,
  CreditCard,
  Database,
  FlaskConical,
  HelpCircle,
  Image as ImageIcon,
  LayoutDashboard,
  LogOut,
  Megaphone,
  Menu,
  MessageSquareCode,
  Settings,
  Sparkles,
  Users,
  X,
} from 'lucide-react';
import { useAuth } from '../../contexts/AuthContext';

const NAV_ITEMS = [
  { to: '/app/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/app/assistant', label: 'H&R AI Assistant', icon: MessageSquareCode },
  { to: '/app/campaigns', label: 'Campaigns', icon: Megaphone },
  { to: '/app/agent', label: 'Agent Tasks & Approvals', icon: Activity },
  { to: '/app/creatives', label: 'Creative Intelligence', icon: ImageIcon },
  { to: '/app/evidence', label: 'Evidence Explorer', icon: Database },
  { to: '/app/experiments', label: 'Comparisons & Tests', icon: FlaskConical },
  { to: '/app/analytics', label: 'Analytics & Reports', icon: BarChart3 },
  { to: '/app/team', label: 'Team Management', icon: Users },
  { to: '/app/billing', label: 'Billing & Plans', icon: CreditCard },
  { to: '/app/settings', label: 'Settings & Integrations', icon: Settings },
  { to: '/how-it-works', label: 'Help & Docs', icon: HelpCircle },
];

export function SaaSLayout({ children }: { children: React.ReactNode }) {
  const { user, organization, organizations, switchOrganization, logout } = useAuth();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const navigate = useNavigate();

  async function handleLogout() {
    await logout();
    navigate('/login');
  }

  return (
    <div className="app-shell">
      <aside className={`sidebar ${sidebarOpen ? 'open' : ''}`}>
        <div className="brand">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <NavLink to="/app/dashboard" className="brand-title">
              <span className="landing-brand-icon" style={{ width: 32, height: 32, borderRadius: 10 }}>
                <Sparkles size={16} />
              </span>
              <span style={{ fontSize: 15 }}>H&amp;R Orchestrator</span>
            </NavLink>
            <button className="mobile-menu-btn" onClick={() => setSidebarOpen(false)} aria-label="Close menu">
              <X size={16} />
            </button>
          </div>
          <div className="brand-sub">Enterprise Marketing AI SaaS</div>
        </div>

        {organizations.length > 0 && (
          <div style={{ padding: '0 6px 10px' }}>
            <select
              className="select"
              style={{ background: 'rgba(255,255,255,0.1)', color: '#fff', borderColor: 'rgba(255,255,255,0.2)', fontSize: 12 }}
              value={organization?.id || ''}
              onChange={(e) => switchOrganization(e.target.value)}
              aria-label="Switch organization"
            >
              {organizations.map((org) => (
                <option key={org.id} value={org.id} style={{ color: '#16162d' }}>
                  {org.name} ({org.role})
                </option>
              ))}
            </select>
          </div>
        )}

        <div style={{ display: 'flex', flexDirection: 'column', gap: 4, overflowY: 'auto', flex: 1 }}>
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
              onClick={() => setSidebarOpen(false)}
            >
              <Icon size={16} />
              <span>{label}</span>
            </NavLink>
          ))}
        </div>

        <div className="sidebar-footer-card" style={{ marginTop: 12 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6, fontWeight: 700 }}>
            <Bot size={16} color="#a78bfa" />
            <span>{organization?.name || 'Organization'}</span>
          </div>
          <div style={{ fontSize: 11, color: '#cbd5e1', marginTop: 2 }}>
            Role: <strong>{organization?.role}</strong>
          </div>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <button className="mobile-menu-btn" onClick={() => setSidebarOpen(true)} aria-label="Open menu">
            <Menu size={16} />
            <span>Menu</span>
          </button>

          <div style={{ fontSize: 13, color: '#646a86', fontWeight: 600 }}>
            {organization?.name} · <span className="badge badge-info">{organization?.role}</span>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span style={{ fontSize: 13, color: '#334155', fontWeight: 600 }}>
              {user?.full_name} ({user?.email})
            </span>
            <button className="btn" onClick={handleLogout} style={{ padding: '6px 14px' }}>
              <LogOut size={14} />
              <span>Sign Out</span>
            </button>
          </div>
        </header>
        <main className="content">{children}</main>
      </div>
    </div>
  );
}
