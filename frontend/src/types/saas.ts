export type RoleType = 'owner' | 'admin' | 'manager' | 'analyst' | 'viewer';

export interface UserInfo {
  id: string;
  email: string;
  full_name: string;
  avatar_url?: string | null;
  is_verified: boolean;
}

export interface OrganizationSummary {
  id: string;
  name: string;
  slug: string;
  industry?: string | null;
  default_timezone?: string;
  role: RoleType;
  permissions?: string[];
}

export interface CampaignItem {
  id: string;
  organization_id: string;
  name: string;
  source_campaign_id?: string | null;
  description?: string | null;
  objective: 'cost_per_outcome' | 'max_confirmed_outcomes' | 'net_value';
  success_event: string;
  secondary_metric?: string | null;
  secondary_operator?: string | null;
  secondary_limit_pct?: number | null;
  budget_usd: number;
  allocated_budget_usd: number;
  remaining_budget_usd: number;
  status: 'draft' | 'active' | 'paused' | 'archived';
  as_of: string;
  decision_deadline?: string | null;
  target_audience?: string | null;
  brief_text?: string | null;
  created_at: string;
  updated_at: string;
}

export interface AgentTaskItem {
  id: string;
  campaign_id?: string | null;
  conversation_id?: string | null;
  task_type: string;
  user_request: string;
  interpreted_objective?: string | null;
  parameters: Record<string, unknown>;
  status: string;
  operating_mode?: string | null;
  model_used?: string | null;
  tools_selected: string[];
  execution_logs: Array<Record<string, unknown>>;
  evidence_refs: Array<{ source_id: string; detail: string }>;
  result: Record<string, any>;
  error?: string | null;
  created_at: string;
  completed_at?: string | null;
}

export interface ApprovalItem {
  id: string;
  task_id: string;
  campaign_id?: string | null;
  action_type: string;
  title: string;
  proposed_changes: Record<string, any>;
  budget_impact_usd: number;
  warnings: string[];
  supporting_evidence: Array<{ source_id: string; detail: string }>;
  status: 'pending' | 'approved' | 'rejected';
  review_note?: string | null;
  created_at: string;
}

