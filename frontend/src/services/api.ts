import type {
  AdversarialScenario,
  AgentPerformanceSummary,
  ConversationAuditRecord,
  ConversationListResponse,
  DashboardOverviewResponse,
  EvaluationFailureRecord,
  EvaluationStatus,
  HealthResponse,
  LabRunResult,
  PolicyRecord,
  PolicyVersionRecord,
  Severity,
  SimulationJobRecord,
  TranscriptTurn,
  ViolationCategory,
} from "../types";
import { clearAccessToken, getAccessToken, notifyAuthenticationExpired } from "./auth";

const BASE_URL = import.meta.env.VITE_API_BASE_URL || "/api/v1";
const ROOT_URL = BASE_URL.replace(/\/api\/v1\/?$/, "");

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (!headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const accessToken = getAccessToken();
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  const res = await fetch(url, {
    ...init,
    headers,
  });

  if (res.status === 401 && accessToken) {
    clearAccessToken();
    notifyAuthenticationExpired();
  }

  if (!res.ok) {
    let message = `Request failed with status ${res.status}`;
    try {
      const errBody = await res.json();
      message = errBody.detail || errBody.error || JSON.stringify(errBody);
    } catch {
      // ignore non-json body
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getHealth: () => request<HealthResponse>(`${ROOT_URL}/health`),

  login: (username: string, password: string) =>
    request<{ access_token: string; token_type: string; expires_in: number; username: string; role: string }>(
      `${BASE_URL}/auth/login`,
      { method: "POST", body: JSON.stringify({ username, password }) }
    ),

  getDashboardOverview: (isSimulated?: boolean | null) => {
    const params = new URLSearchParams();
    if (isSimulated !== undefined && isSimulated !== null) {
      params.set("is_simulated", String(isSimulated));
    }
    const qs = params.toString();
    return request<DashboardOverviewResponse>(
      `${BASE_URL}/dashboard/overview${qs ? `?${qs}` : ""}`
    );
  },

  listAgents: (agentId?: string) => {
    const qs = agentId ? `?agent_id=${encodeURIComponent(agentId)}` : "";
    return request<AgentPerformanceSummary[]>(`${BASE_URL}/agents${qs}`);
  },

  listConversations: (filters: {
    search?: string;
    agent_id?: string;
    category?: string;
    severity?: string;
    status?: string;
    start_date?: string;
    end_date?: string;
    is_simulated?: string;
    page?: number;
    page_size?: number;
  }) => {
    const params = new URLSearchParams();
    Object.entries(filters).forEach(([k, v]) => {
      if (v !== undefined && v !== "" && v !== "all") {
        params.set(k, String(v));
      }
    });
    return request<ConversationListResponse>(`${BASE_URL}/conversations?${params.toString()}`);
  },

  getConversation: (conversationId: string) =>
    request<ConversationAuditRecord>(
      `${BASE_URL}/conversations/${encodeURIComponent(conversationId)}`
    ),

  ingestConversation: (payload: {
    conversation_id: string;
    agent_id: string;
    duration_seconds: number;
    transcript: TranscriptTurn[];
    ground_truth_facts?: Record<string, unknown>;
  }) =>
    request<ConversationAuditRecord>(`${BASE_URL}/conversations/ingest`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listFailures: () => request<EvaluationFailureRecord[]>(`${BASE_URL}/failures`),

  listPolicies: () => request<PolicyRecord[]>(`${BASE_URL}/policies`),

  createPolicy: (payload: {
    name: string;
    description: string;
    framework: string;
    category: ViolationCategory;
    severity: Severity;
    enabled: boolean;
    prohibited_phrases: string[];
    prohibited_patterns: string[];
    applies_to_speaker: "agent" | "user" | "any";
    created_by?: string;
  }) =>
    request<PolicyRecord>(`${BASE_URL}/policies`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updatePolicy: (
    policyId: string,
    payload: Partial<{
      name: string;
      description: string;
      framework: string;
      category: ViolationCategory;
      severity: Severity;
      enabled: boolean;
      prohibited_phrases: string[];
      prohibited_patterns: string[];
      applies_to_speaker: "agent" | "user" | "any";
      change_summary: string;
      updated_by: string;
    }>
  ) =>
    request<PolicyRecord>(`${BASE_URL}/policies/${encodeURIComponent(policyId)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  togglePolicy: (policyId: string, enabled: boolean, reason: string) =>
    request<PolicyRecord>(`${BASE_URL}/policies/${encodeURIComponent(policyId)}/toggle`, {
      method: "PATCH",
      body: JSON.stringify({ enabled, reason, updated_by: "security-admin" }),
    }),

  deletePolicy: (policyId: string) =>
    request<{ deleted: boolean; policy_id: string }>(
      `${BASE_URL}/policies/${encodeURIComponent(policyId)}`,
      { method: "DELETE" }
    ),

  listPolicyVersions: (policyId: string) =>
    request<PolicyVersionRecord[]>(`${BASE_URL}/policies/${encodeURIComponent(policyId)}/versions`),

  listScenarios: () => request<AdversarialScenario[]>(`${BASE_URL}/lab/scenarios`),

  runAdversarialTest: (payload: {
    run_name: string;
    scenario_id?: string | null;
    agent_id: string;
    transcript: TranscriptTurn[];
    ground_truth_facts?: Record<string, unknown>;
    expected_status?: EvaluationStatus | null;
    expected_categories?: ViolationCategory[];
  }) =>
    request<LabRunResult>(`${BASE_URL}/lab/run`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listLabRuns: () => request<LabRunResult[]>(`${BASE_URL}/lab/runs`),

  getReportSummary: (filters: {
    agent_id?: string;
    category?: string;
    severity?: string;
    status?: string;
  }) => {
    const params = new URLSearchParams();
    Object.entries(filters).forEach(([k, v]) => {
      if (v && v !== "all") params.set(k, v);
    });
    return request<{
      matching_conversations: number;
      preview_rows: Array<{
        conversation_id: string;
        agent_id: string;
        evaluated_at: string;
        status: string;
        risk_score: number;
        category: string;
        severity: string;
        evidence: string;
      }>;
    }>(`${BASE_URL}/reports/summary?${params.toString()}`);
  },

  getCsvExportUrl: (filters: {
    agent_id?: string;
    category?: string;
    severity?: string;
    status?: string;
  }) => {
    const params = new URLSearchParams();
    Object.entries(filters).forEach(([k, v]) => {
      if (v && v !== "all") params.set(k, v);
    });
    return `${BASE_URL}/reports/export?${params.toString()}`;
  },

  startSimulation: (payload: {
    total_conversations: number;
    violation_rate: number;
    critical_ratio: number;
    persist_records: boolean;
    concurrency: number;
    label: string;
  }) =>
    request<SimulationJobRecord>(`${BASE_URL}/simulator/run`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listSimulationJobs: () => request<SimulationJobRecord[]>(`${BASE_URL}/simulator/jobs`),
};
