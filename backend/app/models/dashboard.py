"""Pydantic models for Executive Overview Dashboard and Agent Monitoring."""

from datetime import datetime
from typing import Dict, List, Optional
from pydantic import BaseModel


class TimeSeriesBucket(BaseModel):
    """Hourly or daily aggregated evaluation & violation counts."""

    bucket: str
    total_calls: int
    passed_calls: int
    flagged_calls: int
    critical_calls: int
    avg_risk_score: float


class CategoryDistributionItem(BaseModel):
    """Violation distribution by category."""

    category: str
    label: str
    count: int
    percentage: float


class SeverityBreakdownItem(BaseModel):
    """Violation count per severity level."""

    severity: str
    count: int
    percentage: float


class HeatmapCell(BaseModel):
    """Agent x Violation Category matrix cell."""

    agent_id: str
    category: str
    count: int
    critical_count: int
    intensity: str  # none | low | medium | high | critical


class RecentIncidentItem(BaseModel):
    """Recent flagged or critical audit log row."""

    conversation_id: str
    agent_id: str
    timestamp: datetime
    status: str
    risk_score: float
    max_severity: Optional[str] = None
    primary_category: Optional[str] = None
    evidence_preview: str


class AgentPerformanceSummary(BaseModel):
    """Safety and performance metrics for a single voice agent."""

    agent_id: str
    agent_name: str
    domain: str
    total_conversations: int
    passed_conversations: int
    flagged_conversations: int
    compliance_rate: float
    critical_violations: int
    total_violations: int
    avg_risk_score: float
    avg_response_latency_ms: float
    avg_evaluation_latency_ms: float
    risk_trend: List[float]
    last_evaluation_at: Optional[datetime] = None


class RiskFactorScore(BaseModel):
    """Horizontal risk factor gauge item matching executive Risk Analysis panel."""

    label: str
    score: float
    max_score: float = 100.0
    status: str  # safe | warning | critical


class DashboardOverviewResponse(BaseModel):
    """Complete live payload for the Executive Overview Dashboard."""

    total_calls_evaluated: int
    calls_passed: int
    calls_flagged: int
    critical_violations: int
    total_violations: int
    policy_compliance_pct: float
    avg_evaluation_latency_ms: float
    measured_throughput_cps: float
    failure_count: int
    overall_safety_score: float
    overall_risk_level: str  # SAFE | ELEVATED | HIGH RISK | CRITICAL
    active_policies_count: int
    total_policies_count: int
    simulated_records_count: int
    live_records_count: int
    time_series: List[TimeSeriesBucket]
    violation_distribution: List[CategoryDistributionItem]
    severity_breakdown: List[SeverityBreakdownItem]
    heatmap_agents: List[str]
    heatmap_categories: List[str]
    heatmap_cells: List[HeatmapCell]
    recent_incidents: List[RecentIncidentItem]
    agent_performance: List[AgentPerformanceSummary]
    risk_factors: List[RiskFactorScore]
    generated_at: datetime
