import React, { useState } from 'react';
import { NavLink } from 'react-router-dom';
import {
  Activity,
  BarChart3,
  Bot,
  CheckCircle2,
  FlaskConical,
  LayoutDashboard,
  Menu,
  SearchCheck,
  Settings,
  X,
} from 'lucide-react';
import { ModeBanner } from '../components/ModeBanner';

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/analysis', label: 'Campaign Analysis', icon: SearchCheck },
  { to: '/activity', label: 'Agent Activity', icon: Activity },
  { to: '/performance', label: 'Campaign Performance', icon: BarChart3 },
  { to: '/experiments', label: 'Experiment Analysis', icon: FlaskConical },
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
            <div className="brand-title">
              <Bot size={20} color="#38bdf8" />
              <span>Orchestrate AI</span>
            </div>
            <button
              className="mobile-menu-btn"
              onClick={() => setSidebarOpen(false)}
              aria-label="Close navigation"
            >
              <X size={16} />
            </button>
          </div>
          <div className="brand-sub">Zero-Cost Autonomous Campaign Agent</div>
        </div>

        {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            end={to === '/'}
            className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
            onClick={() => setSidebarOpen(false)}
          >
            <Icon size={17} />
            <span>{label}</span>
          </NavLink>
        ))}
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
          <div style={{ fontSize: 13, color: '#94a3b8' }}>
            Evidence-Grounded Budget Allocation &amp; A/B Decision Platform
          </div>
          <ModeBanner health={health} />
        </header>
        <main className="content">{children}</main>
      </div>
    </div>
  );
}
