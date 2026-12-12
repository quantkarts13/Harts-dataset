import React from 'react';
import { StatusBadge } from './StatusBadge';

const MODE_LABELS = {
  local_ai: 'Mode 1: Local AI (Ollama)',
  free_hosted_deterministic: 'Mode 2: Free Hosted (Deterministic Fallback)',
  local_deterministic_fallback: 'Deterministic Fallback (Ollama Offline)',
};

export function ModeBanner({ health }) {
  if (!health) {
    return <StatusBadge status="muted" label="Connecting to backend..." />;
  }
  const mode = health.operating_mode || 'free_hosted_deterministic';
  const model = health.ollama?.configured_model;
  return (
    <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
      <StatusBadge
        status={health.status === 'ok' ? 'ok' : 'error'}
        label={health.status === 'ok' ? 'Backend Connected' : 'Backend Offline'}
      />
      <StatusBadge
        status={mode}
        label={
          mode === 'local_ai' && model
            ? `${MODE_LABELS[mode]} · ${model}`
            : MODE_LABELS[mode] || mode
        }
      />
      <span className="badge badge-muted">Zero-Cost Stack (₹0)</span>
    </div>
  );
}

