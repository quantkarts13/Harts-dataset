const ACCESS_KEY = 'hr_access_token';
const REFRESH_KEY = 'hr_refresh_token';
const ORG_KEY = 'hr_org_id';

export function getStoredTokens() {
  return {
    accessToken: localStorage.getItem(ACCESS_KEY),
    refreshToken: localStorage.getItem(REFRESH_KEY),
    orgId: localStorage.getItem(ORG_KEY),
  };
}

export function setStoredTokens(accessToken: string | null, refreshToken?: string | null, orgId?: string | null) {
  if (accessToken) localStorage.setItem(ACCESS_KEY, accessToken);
  else localStorage.removeItem(ACCESS_KEY);

  if (refreshToken !== undefined) {
    if (refreshToken) localStorage.setItem(REFRESH_KEY, refreshToken);
    else localStorage.removeItem(REFRESH_KEY);
  }
  if (orgId !== undefined) {
    if (orgId) localStorage.setItem(ORG_KEY, orgId);
    else localStorage.removeItem(ORG_KEY);
  }
}

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '');

async function rawFetch(path: string, options: RequestInit = {}, retry = true): Promise<Response> {
  const { accessToken, refreshToken, orgId } = getStoredTokens();
  const headers = new Headers(options.headers || {});
  if (accessToken && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${accessToken}`);
  }
  if (orgId && !headers.has('X-Organization-Id')) {
    headers.set('X-Organization-Id', orgId);
  }
  if (!(options.body instanceof FormData) && options.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const res = await fetch(`${API_BASE}/api/v1${path}`, { ...options, headers });

  if (res.status === 401 && retry && refreshToken && !path.startsWith('/auth/')) {
    const refRes = await fetch(`${API_BASE}/api/v1/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refreshToken, organization_id: orgId }),
    });
    if (refRes.ok) {
      const refData = await refRes.json();
      setStoredTokens(refData.access_token, refData.refresh_token);
      return rawFetch(path, options, false);
    }
    setStoredTokens(null, null, null);
  }
  return res;
}

export async function apiRequest<T = any>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await rawFetch(path, options);
  const text = await res.text();
  let data: any = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { detail: text };
  }
  if (!res.ok) {
    throw new Error(data?.detail || data?.message || `Request failed (${res.status})`);
  }
  return data as T;
}

export async function apiDownload(path: string, filename: string) {
  const res = await rawFetch(path);
  if (!res.ok) throw new Error(`Download failed (${res.status})`);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export const saasApi = {
  // Auth
  register: (body: any) => apiRequest('/auth/register', { method: 'POST', body: JSON.stringify(body) }),
  login: (body: any) => apiRequest('/auth/login', { method: 'POST', body: JSON.stringify(body) }),
  logout: () => apiRequest('/auth/logout', { method: 'POST', body: JSON.stringify({}) }),
  verifyEmail: (token: string) => apiRequest('/auth/verify-email', { method: 'POST', body: JSON.stringify({ token }) }),
  forgotPassword: (email: string) => apiRequest('/auth/forgot-password', { method: 'POST', body: JSON.stringify({ email }) }),
  resetPassword: (body: any) => apiRequest('/auth/reset-password', { method: 'POST', body: JSON.stringify(body) }),
  me: () => apiRequest('/auth/me'),
  updateProfile: (body: any) => apiRequest('/auth/me', { method: 'PUT', body: JSON.stringify(body) }),
  changePassword: (body: any) => apiRequest('/auth/change-password', { method: 'POST', body: JSON.stringify(body) }),
  sessions: () => apiRequest('/auth/sessions'),
  revokeSession: (id: string) => apiRequest(`/auth/sessions/${id}`, { method: 'DELETE' }),

  // Organizations & Team
  createOrg: (body: any) => apiRequest('/organizations', { method: 'POST', body: JSON.stringify(body) }),
  currentOrg: () => apiRequest('/organizations/current'),
  updateOrg: (body: any) => apiRequest('/organizations/current', { method: 'PUT', body: JSON.stringify(body) }),
  team: () => apiRequest('/organizations/team'),
  inviteMember: (body: any) => apiRequest('/organizations/team/invite', { method: 'POST', body: JSON.stringify(body) }),
  acceptInvite: (token: string) => apiRequest('/organizations/team/accept-invite', { method: 'POST', body: JSON.stringify({ token }) }),
  updateMemberRole: (id: string, role: string) => apiRequest(`/organizations/team/${id}`, { method: 'PATCH', body: JSON.stringify({ role }) }),
  removeMember: (id: string) => apiRequest(`/organizations/team/${id}`, { method: 'DELETE' }),
  auditLogs: () => apiRequest('/organizations/audit-logs'),

  // Campaigns
  competitionPresets: () => apiRequest('/campaigns/catalog/competition-presets'),
  campaigns: (params: Record<string, string | number> = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== '' && v !== undefined && v !== null) qs.set(k, String(v));
    });
    return apiRequest(`/campaigns?${qs.toString()}`);
  },
  campaignDetail: (id: string) => apiRequest(`/campaigns/${id}`),
  createCampaign: (body: any) => apiRequest('/campaigns', { method: 'POST', body: JSON.stringify(body) }),
  updateCampaign: (id: string, body: any) => apiRequest(`/campaigns/${id}`, { method: 'PUT', body: JSON.stringify(body) }),
  archiveCampaign: (id: string) => apiRequest(`/campaigns/${id}/archive`, { method: 'POST' }),
  deleteCampaign: (id: string) => apiRequest(`/campaigns/${id}`, { method: 'DELETE' }),
  addScope: (id: string, body: any) => apiRequest(`/campaigns/${id}/scopes`, { method: 'POST', body: JSON.stringify(body) }),
  addAd: (id: string, body: any) => apiRequest(`/campaigns/${id}/ads`, { method: 'POST', body: JSON.stringify(body) }),

  // Creatives
  creatives: (campaignId?: string) => apiRequest(`/creatives${campaignId ? `?campaign_id=${campaignId}` : ''}`),
  uploadCreative: (formData: FormData) => apiRequest('/creatives/upload', { method: 'POST', body: formData }),
  analyzeCreative: (id: string) => apiRequest(`/creatives/${id}/analyze`, { method: 'POST' }),
  deleteCreative: (id: string) => apiRequest(`/creatives/${id}`, { method: 'DELETE' }),

  // Evidence
  evidence: (params: Record<string, string> = {}) => {
    const qs = new URLSearchParams(params);
    return apiRequest(`/evidence?${qs.toString()}`);
  },
  createEvidence: (body: any) => apiRequest('/evidence', { method: 'POST', body: JSON.stringify(body) }),
  uploadCsvEvidence: (formData: FormData) => apiRequest('/evidence/upload-csv', { method: 'POST', body: formData }),

  // Experiments & Comparisons
  experiments: () => apiRequest('/experiments'),
  createExperiment: (body: any) => apiRequest('/experiments', { method: 'POST', body: JSON.stringify(body) }),
  compareAds: (body: any) => apiRequest('/comparisons/ads', { method: 'POST', body: JSON.stringify(body) }),

  // H&R AI Assistant & Tasks & Approvals
  conversations: (search = '') => apiRequest(`/agent/conversations?search=${encodeURIComponent(search)}`),
  conversationDetail: (id: string) => apiRequest(`/agent/conversations/${id}`),
  assistantChat: (body: any) => apiRequest('/agent/assistant/chat', { method: 'POST', body: JSON.stringify(body) }),
  runStructuredTask: (body: any) => apiRequest('/agent/tasks', { method: 'POST', body: JSON.stringify(body) }),
  tasks: (status = '') => apiRequest(`/agent/tasks${status ? `?status=${status}` : ''}`),
  retryTask: (id: string) => apiRequest(`/agent/tasks/${id}/retry`, { method: 'POST' }),
  cancelTask: (id: string) => apiRequest(`/agent/tasks/${id}/cancel`, { method: 'POST' }),
  approvals: (status = '') => apiRequest(`/agent/approvals${status ? `?status=${status}` : ''}`),
  decideApproval: (id: string, body: any) => apiRequest(`/agent/approvals/${id}/decision`, { method: 'POST', body: JSON.stringify(body) }),

  // Analytics & Reports
  dashboard: () => apiRequest('/analytics/dashboard'),
  analyticsOverview: (params: Record<string, string> = {}) => {
    const qs = new URLSearchParams(params);
    return apiRequest(`/analytics/overview?${qs.toString()}`);
  },
  downloadCsvReport: () => apiDownload('/reports/export.csv', 'hr-orchestrator-campaigns.csv'),
  downloadPdfReport: () => apiDownload('/reports/export.pdf', 'hr-orchestrator-executive-report.pdf'),

  // Billing & Integrations
  plans: () => apiRequest('/billing/plans'),
  subscription: () => apiRequest('/billing/subscription'),
  subscribe: (plan: string) => apiRequest('/billing/subscribe', { method: 'POST', body: JSON.stringify({ plan }) }),
  cancelSubscription: () => apiRequest('/billing/cancel', { method: 'POST' }),
  invoices: () => apiRequest('/billing/invoices'),
  integrations: () => apiRequest('/integrations'),
  connectIntegration: (body: any) => apiRequest('/integrations', { method: 'POST', body: JSON.stringify(body) }),
  disconnectIntegration: (id: string) => apiRequest(`/integrations/${id}`, { method: 'DELETE' }),
};

export const hartsApi = {
  overview: () => apiRequest<any>('/harts/overview'),
  resolveAlert: (id: string) => apiRequest(`/harts/monitoring/alerts/${id}/resolve`, { method: 'POST' }),
  connectors: () => apiRequest<any>('/harts/connectors'),
  sources: () => apiRequest<any>('/harts/sources'),
  createSource: (body: any) => apiRequest<any>('/harts/sources', { method: 'POST', body: JSON.stringify(body) }),
  testSource: (id: string) => apiRequest<any>(`/harts/sources/${id}/test`, { method: 'POST' }),
  ingestSource: (id: string, body: any) => apiRequest<any>(`/harts/sources/${id}/ingest`, { method: 'POST', body: JSON.stringify(body) }),
  deleteSource: (id: string) => apiRequest<any>(`/harts/sources/${id}`, { method: 'DELETE' }),
  datasets: (layer = '') => apiRequest<any>(`/harts/datasets${layer ? `?layer=${layer}` : ''}`),
  uploadDataset: (formData: FormData) => apiRequest<any>('/harts/datasets/upload', { method: 'POST', body: formData }),
  datasetDetail: (id: string) => apiRequest<any>(`/harts/datasets/${id}`),
  datasetPreview: (id: string, limit = 50, versionId?: string) =>
    apiRequest<any>(`/harts/datasets/${id}/preview?limit=${limit}${versionId ? `&version_id=${versionId}` : ''}`),
  exportDataset: (id: string, fmt: string, filename: string) => apiDownload(`/harts/datasets/${id}/export?fmt=${fmt}`, filename),
  rollbackDataset: (id: string, targetVersionId: string) =>
    apiRequest<any>(`/harts/datasets/${id}/rollback`, { method: 'POST', body: JSON.stringify({ target_version_id: targetVersionId }) }),
  runProfile: (id: string) => apiRequest<any>(`/harts/datasets/${id}/profile`, { method: 'POST' }),
  getProfile: (id: string) => apiRequest<any>(`/harts/datasets/${id}/profile`),
  runQuality: (id: string) => apiRequest<any>(`/harts/datasets/${id}/quality`, { method: 'POST' }),
  getQuality: (id: string) => apiRequest<any>(`/harts/datasets/${id}/quality`),
  runSecurityScan: (id: string) => apiRequest<any>(`/harts/datasets/${id}/security-scan`, { method: 'POST' }),
  getSecurity: (id: string) => apiRequest<any>(`/harts/datasets/${id}/security`),
  resolveQuarantine: (id: string, action: string) =>
    apiRequest<any>(`/harts/quarantine/${id}/resolve`, { method: 'POST', body: JSON.stringify({ action }) }),
  runPrivacyScan: (id: string, applyMasking = false) =>
    apiRequest<any>(`/harts/datasets/${id}/privacy-scan`, { method: 'POST', body: JSON.stringify({ apply_masking: applyMasking }) }),
  cleanDataset: (id: string, operations: string[], targetLayer = 'silver') =>
    apiRequest<any>(`/harts/datasets/${id}/clean`, { method: 'POST', body: JSON.stringify({ operations, target_layer: targetLayer }) }),
  transformDataset: (id: string, steps: any[], targetLayer = 'gold') =>
    apiRequest<any>(`/harts/datasets/${id}/transform`, { method: 'POST', body: JSON.stringify({ steps, target_layer: targetLayer }) }),
  integrateDatasets: (body: any) => apiRequest<any>('/harts/datasets/integrate', { method: 'POST', body: JSON.stringify(body) }),
  pipelines: () => apiRequest<any>('/harts/pipelines'),
  createPipeline: (body: any) => apiRequest<any>('/harts/pipelines', { method: 'POST', body: JSON.stringify(body) }),
  runPipeline: (id: string, datasetId: string) =>
    apiRequest<any>(`/harts/pipelines/${id}/run?dataset_id=${encodeURIComponent(datasetId)}`, { method: 'POST' }),
  warehouseTables: () => apiRequest<any>('/harts/warehouse/tables'),
  publishWarehouse: (body: any) => apiRequest<any>('/harts/warehouse/publish', { method: 'POST', body: JSON.stringify(body) }),
  queryWarehouse: (sql: string, limit = 200) =>
    apiRequest<any>('/harts/warehouse/query', { method: 'POST', body: JSON.stringify({ sql, limit }) }),
  lineage: () => apiRequest<any>('/harts/lineage'),
  policies: () => apiRequest<any>('/harts/governance/policies'),
  createPolicy: (body: any) => apiRequest<any>('/harts/governance/policies', { method: 'POST', body: JSON.stringify(body) }),
  agentCatalog: () => apiRequest<any>('/harts/agents/catalog'),
  orchestrate: (body: any) => apiRequest<any>('/harts/orchestrate', { method: 'POST', body: JSON.stringify(body) }),
  orchestrateRuns: () => apiRequest<any>('/harts/orchestrate/runs'),
  approveOrchestrateRun: (id: string) => apiRequest<any>(`/harts/orchestrate/runs/${id}/approve`, { method: 'POST' }),
};

export const hartsPlatformApi = {
  capabilities: () => apiRequest<any>('/harts/runtime/capabilities'),
  contracts: (datasetId = '') => apiRequest<any>(`/harts/contracts${datasetId ? `?dataset_id=${encodeURIComponent(datasetId)}` : ''}`),
  createContract: (body: any) => apiRequest<any>('/harts/contracts', { method: 'POST', body: JSON.stringify(body) }),
  changeManifests: (datasetId = '') => apiRequest<any>(`/harts/change-manifests${datasetId ? `?dataset_id=${encodeURIComponent(datasetId)}` : ''}`),
  runChangeManifest: (body: any) => apiRequest<any>('/harts/change-manifests', { method: 'POST', body: JSON.stringify(body) }),
  stagingBatches: () => apiRequest<any>('/harts/staging/batches'),
  stageBatch: (body: any) => apiRequest<any>('/harts/staging/batches', { method: 'POST', body: JSON.stringify(body) }),
  mergeBatch: (batchId: string, targetLayer = 'silver') =>
    apiRequest<any>(`/harts/staging/batches/${batchId}/merge`, { method: 'POST', body: JSON.stringify({ target_layer: targetLayer }) }),
  commits: () => apiRequest<any>('/harts/commits'),
  rollbackCommit: (commitId: string) => apiRequest<any>(`/harts/commits/${commitId}/rollback`, { method: 'POST' }),
  rejectedRecords: (datasetId = '') => apiRequest<any>(`/harts/rejected-records${datasetId ? `?dataset_id=${encodeURIComponent(datasetId)}` : ''}`),
  resolveRejected: (recordId: string, body: any) =>
    apiRequest<any>(`/harts/rejected-records/${recordId}/resolve`, { method: 'POST', body: JSON.stringify(body) }),
  dagRuns: () => apiRequest<any>('/harts/dags/runs'),
  executeDag: (body: any) => apiRequest<any>('/harts/dags/execute', { method: 'POST', body: JSON.stringify(body) }),
  cancelDag: (runId: string) => apiRequest<any>(`/harts/dags/runs/${runId}/cancel`, { method: 'POST' }),
  recommendations: (datasetId: string) => apiRequest<any>(`/harts/datasets/${datasetId}/recommendations`),
  approvals: () => apiRequest<any>('/harts/approvals'),
  createApproval: (body: any) => apiRequest<any>('/harts/approvals', { method: 'POST', body: JSON.stringify(body) }),
  decideApproval: (id: string, decision: string, note = '') =>
    apiRequest<any>(`/harts/approvals/${id}/decide`, { method: 'POST', body: JSON.stringify({ decision, note }) }),
  executeApproval: (id: string) => apiRequest<any>(`/harts/approvals/${id}/execute`, { method: 'POST' }),
};

export const hartsConverterApi = {
  analyzeSchema: (datasetId: string, forceSingleTable = false) =>
    apiRequest<any>(`/harts/relational/datasets/${datasetId}/analyze-schema`, {
      method: 'POST',
      body: JSON.stringify({ force_single_table: forceSingleTable }),
    }),
  proposals: (datasetId = '') =>
    apiRequest<any>(`/harts/relational/proposals${datasetId ? `?dataset_id=${encodeURIComponent(datasetId)}` : ''}`),
  updateRelationships: (proposalId: string, confirmedIds: string[], rejectedIds: string[]) =>
    apiRequest<any>(`/harts/relational/proposals/${proposalId}`, {
      method: 'PATCH',
      body: JSON.stringify({ confirmed_relationship_ids: confirmedIds, rejected_relationship_ids: rejectedIds }),
    }),
  approveProposal: (proposalId: string) =>
    apiRequest<any>(`/harts/relational/proposals/${proposalId}/approve`, { method: 'POST' }),
  exportSql: (proposalId: string, dialect = 'postgresql', filename = 'export.sql') =>
    apiDownload(`/harts/relational/proposals/${proposalId}/export-sql?dialect=${encodeURIComponent(dialect)}`, filename),
  exportMongo: (proposalId: string, filename = 'export_mongodb.json') =>
    apiDownload(`/harts/relational/proposals/${proposalId}/export-mongodb`, filename),
  materialize: (proposalId: string, body: { target_type: string; target_url: string; target_schema?: string }) =>
    apiRequest<any>(`/harts/relational/proposals/${proposalId}/materialize`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  materializations: () => apiRequest<any>('/harts/relational/materializations'),
};

export const hartsCopilotApi = {
  status: () => apiRequest<any>('/harts/copilot/status'),
  suggest: (body: { dataset_id: string; prompt: string; schema_only: boolean; mode_override?: string }) =>
    apiRequest<any>('/harts/copilot/suggest', { method: 'POST', body: JSON.stringify(body) }),
  accept: (planId: string, body: { edited_payload?: any; note?: string } = {}) =>
    apiRequest<any>(`/harts/copilot/actions/${planId}/accept`, { method: 'POST', body: JSON.stringify(body) }),
  reject: (planId: string, note = '') =>
    apiRequest<any>(`/harts/copilot/actions/${planId}/reject`, { method: 'POST', body: JSON.stringify({ note }) }),
  rollback: (planId: string) =>
    apiRequest<any>(`/harts/copilot/actions/${planId}/rollback`, { method: 'POST' }),
  history: (datasetId = '') =>
    apiRequest<any>(`/harts/copilot/history${datasetId ? `?dataset_id=${encodeURIComponent(datasetId)}` : ''}`),
};

