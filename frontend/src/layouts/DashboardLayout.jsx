import React, { useState } from 'react';
import { NavLink } from 'react-router-dom';
import {
  Activity,
  BarChart3,
  CheckCircle2,
  FlaskConical,
  Home,
  LayoutDashboard,
  Menu,
  SearchCheck,
  Settings,
  Sparkles,
  Trophy,
  X,
} from 'lucide-react';
import { ModeBanner } from '../components/ModeBanner';

const NAV_ITEMS = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/analysis', label: 'Run Agent', icon: SearchCheck },
  { to: '/activity', label: 'Agent Activity', icon: Activity },
  { to: '/performance', label: 'View Results', icon: BarChart3 },
  { to: '/experiments', label: 'Comparisons', icon: FlaskConical },
  { to: '/evaluation', label: 'Evaluation', icon: CheckCircle2 },
  { to: '/settings', label: 'Settings', icon: Settings },
];

export function DashboardLayout({ health, children }) {
  const [sidebarOpen, setSidebarOpen] = useState(false);

  return (
    <div className="app-shell">
      <aside className={`sidebar ${sidebarOpen ? 'open' : ''}`}>
        <div className="brand">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <NavLink to="/" className="brand-title">
              <span className="landing-brand-icon" style={{ width: 30, height: 30, borderRadius: 9 }}>
                <Sparkles size={16} />
              </span>
              <span>karts marketing</span>
            </NavLink>
            <button
              className="mobile-menu-btn"
              onClick={() => setSidebarOpen(false)}
              aria-label="Close navigation"
            >
              <X size={16} />
            </button>
          </div>
          <div className="brand-sub">Autonomous Campaign AI Agent</div>
        </div>

        <NavLink to="/" end className="nav-link" onClick={() => setSidebarOpen(false)}>
          <Home size={17} />
          <span>Landing Page</span>
        </NavLink>

        {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
            onClick={() => setSidebarOpen(false)}
          >
            <Icon size={17} />
            <span>{label}</span>
          </NavLink>
        ))}

        <div className="sidebar-footer-card">
          <Trophy size={22} color="#fbbf24" style={{ marginBottom: 6 }} />
          <div style={{ fontWeight: 700, fontSize: 13 }}>Build Smarter.</div>
          <div style={{ color: '#c4b5fd', fontWeight: 600 }}>Decide Better.</div>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <button
            className="mobile-menu-btn"
            onClick={() => setSidebarOpen(true)}
            aria-label="Open navigation"
          >
            <Menu size={16} />
            <span>Menu</span>
          </button>
          <div style={{ fontSize: 13, color: '#646a86', fontWeight: 500 }}>
            karts marketing · Evidence-Grounded Campaign Decision Center
          </div>
          <ModeBanner health={health} />
        </header>
        <main className="content">{children}</main>
      </div>
    </div>
  );
}
