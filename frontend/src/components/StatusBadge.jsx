import React from 'react';

const VARIANT_MAP = {
  ok: 'badge-success',
  completed: 'badge-success',
  pass: 'badge-success',
  PASS: 'badge-success',
  confirmed: 'badge-success',
  funded: 'badge-success',
  local_ai: 'badge-info',
  free_hosted_deterministic: 'badge-warning',
  local_deterministic_fallback: 'badge-warning',
  pending: 'badge-warning',
  partial_window: 'badge-warning',
  queued: 'badge-info',
  running: 'badge-info',
  fail: 'badge-danger',
  FAIL: 'badge-danger',
  failed: 'badge-danger',
  failed_constraint: 'badge-danger',
  error: 'badge-danger',
};

export function StatusBadge({ status, label }) {
  const cls = VARIANT_MAP[status] || 'badge-muted';
  return <span className={`badge ${cls}`}>{label || status}</span>;
}

