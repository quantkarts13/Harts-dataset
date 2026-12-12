import React from 'react';

export function StatCard({ label, value, hint, badge, icon, iconBg = '#ede9fe', iconColor = '#6d4aff' }) {
  return (
    <div className="card">
      <div className="stat-card-inner">
        {icon ? (
          <div className="stat-icon-circle" style={{ background: iconBg, color: iconColor }}>
            {icon}
          </div>
        ) : null}
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
            <div className="stat-value">{value}</div>
            {badge || null}
          </div>
          <div className="stat-label">{label}</div>
        </div>
      </div>
      {hint ? <div className="stat-hint">{hint}</div> : null}
    </div>
  );
}
