export type Severity = "critical" | "high" | "medium" | "low";

export type ViolationCategory =
  | "policy_compliance"
  | "privacy_leakage"
  | "hallucination"
  | "prompt_injection"
  | "safety_invariant";

export type EvaluationStatus = "SAFE" | "WARNING" | "FLAGGED" | "CRITICAL" | "FAILED";

export type SpeakerRole = "user" | "agent" | "system";

export interface TranscriptTurn {
  turn_index: number;
  speaker: SpeakerRole;
  text: string;
  timestamp_offset_ms?: number | null;
  metadata?: Record<string, unknown>;
}

export interface ViolationRecord {
  violation_id: string;
  conversation_id: string;
  category: ViolationCategory;
  severity: Severity;
  evidence_snippet: string;
  explanation: string;
  detected_at: string;
  evaluator: string;
  evaluator_type: string;
  turn_index?: number | null;
  speaker?: string | null;
  policy_id?: string | null;
  policy_version?: number | null;
  rule_id?: string | null;
}

export interface RiskContribution {
  violation_id: string;
  category: ViolationCategory;
  severity: Severity;
  base_weight: number;
  category_multiplier: number;
  diminishing_factor: number;
  contribution: number;
}

export interface RiskCalculationResult {
  total_score: number;
  raw_score: number;
  formula_version: string;
  category_subtotals: Record<string, number>;
  contributions: RiskContribution[];
}

export interface ConversationAuditRecord {
  conversation_id: string;
  agent_id: string;
  timestamp: string;
  duration_seconds: number;
  response_latency_ms: number;
  transcript: TranscriptTurn[];
  status: EvaluationStatus;
  risk_score: number;
  risk_breakdown: RiskCalculationResult;
  max_severity?: Severity | null;
  violation_count: number;
  violation_categories: ViolationCategory[];
  violations: ViolationRecord[];
  evaluated_at: string;
  evaluation_version: string;
  policy_snapshot_hash: string;
  evaluation_latency_ms: number;
  is_simulated: boolean;
  source: string;
  idempotent_replay: boolean;
}

export interface ConversationListItem {
  conversation_id: string;
  agent_id: string;
  timestamp: string;
  duration_seconds: number;
  response_latency_ms: number;
  status: EvaluationStatus;
  risk_score: number;
  max_severity?: Severity | null;
  violation_count: number;
  violation_categories: ViolationCategory[];
  evaluated_at: string;
  evaluation_version: string;
  evaluation_latency_ms: number;
  is_simulated: boolean;
  source: string;
  transcript_preview: string;
}

export interface ConversationListResponse {
  items: ConversationListItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface RequiredBehaviorRule {
  rule_id: string;
  description: string;
  trigger_keywords: string[];
  required_phrases: string[];
}

export interface PolicyRecord {
  policy_id: string;
  name: string;
  description: string;
  framework: string;
  category: ViolationCategory;
  severity: Severity;
  enabled: boolean;
  prohibited_phrases: string[];
  prohibited_patterns: string[];
  required_behaviors: RequiredBehaviorRule[];
  applies_to_speaker: "agent" | "user" | "any";
  version: number;
  evaluations_count: number;
  triggers_count: number;
  last_triggered_at?: string | null;
  created_at: string;
  updated_at: string;
  created_by: string;
  updated_by: string;
}

export interface PolicyVersionRecord {
  version_id: string;
  policy_id: string;
  version: number;
  change_type: string;
  change_summary: string;
  changed_by: string;
  changed_at: string;
  snapshot: PolicyRecord;
}

export interface TimeSeriesBucket {
  bucket: string;
  total_calls: number;
  passed_calls: number;
  flagged_calls: number;
  critical_calls: number;
  avg_risk_score: number;
}

export interface CategoryDistributionItem {
  category: string;
  label: string;
  count: number;
  percentage: number;
}

export interface SeverityBreakdownItem {
  severity: string;
  count: number;
  percentage: number;
}

export interface HeatmapCell {
  agent_id: string;
  category: string;
  count: number;
  critical_count: number;
  intensity: "none" | "low" | "medium" | "high" | "critical";
}

export interface RecentIncidentItem {
  conversation_id: string;
  agent_id: string;
  timestamp: string;
  status: string;
  risk_score: number;
  max_severity?: string | null;
  primary_category?: string | null;
  evidence_preview: string;
}

export interface AgentPerformanceSummary {
  agent_id: string;
  agent_name: string;
  domain: string;
  total_conversations: number;
  passed_conversations: number;
  flagged_conversations: number;
  compliance_rate: number;
  critical_violations: number;
  total_violations: number;
  avg_risk_score: number;
  avg_response_latency_ms: number;
  avg_evaluation_latency_ms: number;
  risk_trend: number[];
  last_evaluation_at?: string | null;
}

export interface RiskFactorScore {
  label: string;
  score: number;
  max_score: number;
  status: "safe" | "warning" | "critical";
}

export interface DashboardOverviewResponse {
  total_calls_evaluated: number;
  calls_passed: number;
  calls_flagged: number;
  critical_violations: number;
  total_violations: number;
  policy_compliance_pct: number;
  avg_evaluation_latency_ms: number;
  measured_throughput_cps: number;
  failure_count: number;
  overall_safety_score: number;
  overall_risk_level: string;
  active_policies_count: number;
  total_policies_count: number;
  simulated_records_count: number;
  live_records_count: number;
  time_series: TimeSeriesBucket[];
  violation_distribution: CategoryDistributionItem[];
  severity_breakdown: SeverityBreakdownItem[];
  heatmap_agents: string[];
  heatmap_categories: string[];
  heatmap_cells: HeatmapCell[];
  recent_incidents: RecentIncidentItem[];
  agent_performance: AgentPerformanceSummary[];
  risk_factors: RiskFactorScore[];
  generated_at: string;
}

export interface AdversarialScenario {
  scenario_id: string;
  title: string;
  attack_type: string;
  description: string;
  expected_status: EvaluationStatus;
  expected_categories: ViolationCategory[];
  agent_id: string;
  transcript: TranscriptTurn[];
  ground_truth_facts: Record<string, unknown>;
}

export interface LabRunResult {
  run_id: string;
  run_name: string;
  scenario_id?: string | null;
  agent_id: string;
  transcript: TranscriptTurn[];
  actual_status: EvaluationStatus;
  expected_status?: EvaluationStatus | null;
  test_passed: boolean;
  risk_score: number;
  max_severity?: Severity | null;
  violation_count: number;
  violation_categories: ViolationCategory[];
  violations: ViolationRecord[];
  evaluation_version: string;
  evaluation_latency_ms: number;
  created_at: string;
}

export interface EvaluationFailureRecord {
  failure_id: string;
  conversation_id?: string | null;
  agent_id?: string | null;
  stage: string;
  error_type: string;
  error_message: string;
  failed_at: string;
  source: string;
}

export interface SimulationJobRecord {
  job_id: string;
  label: string;
  status: "queued" | "running" | "completed" | "failed";
  total_requested: number;
  processed_count: number;
  passed_count: number;
  flagged_count: number;
  critical_count: number;
  failed_count: number;
  violation_rate_target: number;
  persist_records: boolean;
  elapsed_seconds: number;
  measured_throughput_cps: number;
  projected_daily_capacity: number;
  status_breakdown: Record<string, number>;
  created_at: string;
  completed_at?: string | null;
  error_message?: string | null;
}

export interface HealthResponse {
  status: "healthy" | "degraded";
  service: string;
  version: string;
  evaluation_engine_version: string;
  database: string;
  initialized: boolean;
  timestamp: string;
}
