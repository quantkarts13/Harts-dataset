const STORAGE_KEY = 'orchestrate_api_base_url';

export function getApiBaseUrl() {
  if (typeof window !== 'undefined') {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved) return saved.replace(/\/+$/, '');
  }
  const envUrl = import.meta.env.VITE_API_BASE_URL;
  return envUrl ? envUrl.replace(/\/+$/, '') : '';
}

export function setApiBaseUrl(url) {
  if (typeof window !== 'undefined') {
    if (!url || !url.trim()) {
      window.localStorage.removeItem(STORAGE_KEY);
    } else {
      window.localStorage.setItem(STORAGE_KEY, url.trim().replace(/\/+$/, ''));
    }
  }
}

async function request(path, options = {}) {
  const base = getApiBaseUrl();
  const res = await fetch(`${base}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  });
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { detail: text };
  }
  if (!res.ok) {
    throw new Error(data?.detail || data?.message || `HTTP ${res.status}`);
  }
  return data;
}

export const api = {
  health: () => request('/api/health'),
  dashboard: () => request('/api/dashboard'),
  campaigns: (params = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
    });
    return request(`/api/campaigns?${qs.toString()}`);
  },
  campaignDetail: (campaignId) => request(`/api/campaigns/${encodeURIComponent(campaignId)}`),
  runAgent: (payload) => request('/api/agent/run', { method: 'POST', body: JSON.stringify(payload) }),
  agentRuns: (limit = 50) => request(`/api/agent/runs?limit=${limit}`),
  agentRun: (runId) => request(`/api/agent/runs/${encodeURIComponent(runId)}`),
  agentRunTrace: (runId) => request(`/api/agent/runs/${encodeURIComponent(runId)}/trace`),
  tools: () => request('/api/tools'),
  performance: () => request('/api/performance'),
  experiments: () => request('/api/experiments'),
  evaluation: (params = {}) => {
    const qs = new URLSearchParams(params);
    return request(`/api/evaluation?${qs.toString()}`);
  },
  runEvaluation: () => request('/api/evaluation/run', { method: 'POST' }),
  models: () => request('/api/models'),
  settings: () => request('/api/settings'),
  updateSettings: (payload) => request('/api/settings', { method: 'POST', body: JSON.stringify(payload) }),
};

