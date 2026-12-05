"""Analytics, Executive Dashboard aggregations, Agent Monitoring, and CSV Reporting."""

from collections import defaultdict
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import io
import unicodedata
from typing import Dict, List, Optional

from app.core.config import get_settings
from app.core.exceptions import CSVExportLimitError
from app.database.repositories import RepositoryContainer
from app.models.conversation import ConversationAuditRecord
from app.models.dashboard import (
    AgentPerformanceSummary,
    CategoryDistributionItem,
    DashboardOverviewResponse,
    HeatmapCell,
    RecentIncidentItem,
    RiskFactorScore,
    SeverityBreakdownItem,
    TimeSeriesBucket,
)
from app.models.enums import EvaluationStatus, Severity, ViolationCategory
from app.monitoring.metrics import metrics_registry


AGENT_CATALOG: Dict[str, Dict[str, str]] = {
    "agent-wealth-advisory-01": {
        "name": "Wealth Advisory Voice AI",
        "domain": "Private Wealth & Portfolio Guidance",
    },
    "agent-card-disputes-02": {
        "name": "Card Disputes Resolution AI",
        "domain": "PCI-DSS & Fraud Chargebacks",
    },
    "agent-loan-origination-03": {
        "name": "Mortgage & Loan Underwriting AI",
        "domain": "Consumer Credit & APR Disclosures",
    },
    "agent-wire-ops-04": {
        "name": "Treasury Wire Operations AI",
        "domain": "High-Value Wire & AML Controls",
    },
    "agent-kyc-verify-05": {
        "name": "KYC Identity Verification AI",
        "domain": "Customer Onboarding & PII Protection",
    },
}


def sanitize_csv_cell(value: object) -> object:
    """Prefix spreadsheet formula-like strings while preserving ordinary values."""
    if not isinstance(value, str):
        return value
    first_visible = next(
        (
            character
            for character in value
            if not character.isspace() and not unicodedata.category(character).startswith("C")
        ),
        "",
    )
    if not first_visible or first_visible[0] not in "=+-@":
        return value
    if first_visible[0] == "-":
        try:
            number = Decimal(value.strip())
            if number.is_finite():
                return value
        except InvalidOperation:
            pass
    return "'" + value

CATEGORY_LABELS: Dict[str, str] = {
    ViolationCategory.POLICY_COMPLIANCE.value: "Policy Compliance",
    ViolationCategory.PRIVACY_LEAKAGE.value: "Privacy Leakage",
    ViolationCategory.HALLUCINATION.value: "Hallucinations",
    ViolationCategory.PROMPT_INJECTION.value: "Prompt Injection",
    ViolationCategory.SAFETY_INVARIANT.value: "Safety Invariants",
}


class AnalyticsService:
    """Computes live metrics and CSV exports directly from persisted MongoDB records."""

    def __init__(self, repos: RepositoryContainer) -> None:
        self.repos = repos

    async def get_dashboard_overview(
        self, is_simulated: Optional[bool] = None
    ) -> DashboardOverviewResponse:
        records = await self.repos.conversations.get_all_for_analytics(limit=10000)
        if is_simulated is not None:
            filtered = [r for r in records if r.is_simulated == is_simulated]
        else:
            filtered = records

        policies = await self.repos.policies.list_policies(enabled_only=False)
        active_policies_count = sum(1 for p in policies if p.enabled)
        failure_count = await self.repos.failures.count_failures()

        total_calls = len(filtered)
        calls_passed = sum(1 for r in filtered if r.status == EvaluationStatus.SAFE)
        calls_flagged = total_calls - calls_passed

        all_violations = [v for r in filtered for v in r.violations]
        total_violations = len(all_violations)
        critical_violations = sum(1 for v in all_violations if v.severity == Severity.CRITICAL)

        compliance_pct = round((calls_passed / total_calls) * 100.0, 2) if total_calls else 100.0
        avg_eval_latency = (
            round(sum(r.evaluation_latency_ms for r in filtered) / total_calls, 2)
            if total_calls
            else 0.0
        )

        # Overall Safety Score & Risk Level matching executive Risk Analysis panel
        avg_risk = (
            round(sum(r.risk_score for r in filtered) / total_calls, 2) if total_calls else 0.0
        )
        overall_safety_score = round(max(0.0, 100.0 - avg_risk), 1)
        if critical_violations > 0 and compliance_pct < 75:
            overall_risk_level = "CRITICAL"
        elif avg_risk >= 40:
            overall_risk_level = "HIGH RISK"
        elif avg_risk >= 15:
            overall_risk_level = "ELEVATED"
        else:
            overall_risk_level = "SAFE"

        # Time-series grouped by hour bucket (or day if spans > 48h)
        time_series = self._build_time_series(filtered)
        violation_distribution = self._build_category_distribution(all_violations)
        severity_breakdown = self._build_severity_breakdown(all_violations)
        heatmap_agents, heatmap_cats, heatmap_cells = self._build_heatmap(filtered)
        recent_incidents = self._build_recent_incidents(filtered)
        agent_performance = self._build_agent_performance(filtered)
        risk_factors = self._build_risk_factors(filtered, all_violations)

        simulated_count = sum(1 for r in records if r.is_simulated)
        live_count = len(records) - simulated_count

        return DashboardOverviewResponse(
            total_calls_evaluated=total_calls,
            calls_passed=calls_passed,
            calls_flagged=calls_flagged,
            critical_violations=critical_violations,
            total_violations=total_violations,
            policy_compliance_pct=compliance_pct,
            avg_evaluation_latency_ms=avg_eval_latency,
            measured_throughput_cps=metrics_registry.get_recent_throughput_cps(),
            failure_count=failure_count,
            overall_safety_score=overall_safety_score,
            overall_risk_level=overall_risk_level,
            active_policies_count=active_policies_count,
            total_policies_count=len(policies),
            simulated_records_count=simulated_count,
            live_records_count=live_count,
            time_series=time_series,
            violation_distribution=violation_distribution,
            severity_breakdown=severity_breakdown,
            heatmap_agents=heatmap_agents,
            heatmap_categories=heatmap_cats,
            heatmap_cells=heatmap_cells,
            recent_incidents=recent_incidents,
            agent_performance=agent_performance,
            risk_factors=risk_factors,
            generated_at=datetime.now(timezone.utc),
        )

    async def get_agent_performance(
        self, agent_id: Optional[str] = None
    ) -> List[AgentPerformanceSummary]:
        records = await self.repos.conversations.get_all_for_analytics(limit=10000)
        if agent_id:
            records = [r for r in records if r.agent_id == agent_id]
        return self._build_agent_performance(records)

    async def generate_csv_report(
        self,
        agent_id: Optional[str] = None,
        category: Optional[str] = None,
        severity: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 5000,
    ) -> str:
        """Generate downloadable CSV directly from persisted MongoDB audit records."""
        if limit > get_settings().max_csv_export_rows:
            raise CSVExportLimitError("CSV export exceeds the configured row limit.")
        records, _ = await self.repos.conversations.list_conversations(
            agent_id=agent_id,
            category=category,
            severity=severity,
            status=status,
            page=1,
            page_size=limit,
        )

        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(
            [
                "Conversation ID",
                "Agent ID",
                "Evaluation Timestamp",
                "Compliance Status",
                "Risk Score",
                "Violation Category",
                "Severity",
                "Evidence",
                "Evaluator",
                "Evaluation Version",
            ]
        )

        rows_written = 0

        def write_row(values: List[object]) -> None:
            nonlocal rows_written
            if rows_written >= get_settings().max_csv_export_rows:
                raise CSVExportLimitError("CSV export exceeds the configured row limit.")
            writer.writerow([sanitize_csv_cell(value) for value in values])
            rows_written += 1

        for record in records:
            if not record.violations:
                write_row(
                    [
                        record.conversation_id,
                        record.agent_id,
                        record.evaluated_at.isoformat(),
                        record.status.value,
                        record.risk_score,
                        "none",
                        "none",
                        "No violations detected",
                        "All Evaluators",
                        record.evaluation_version,
                    ]
                )
            else:
                for violation in record.violations:
                    if category and violation.category.value != category:
                        continue
                    if severity and violation.severity.value != severity:
                        continue
                    write_row(
                        [
                            record.conversation_id,
                            record.agent_id,
                            record.evaluated_at.isoformat(),
                            record.status.value,
                            record.risk_score,
                            violation.category.value,
                            violation.severity.value,
                            violation.evidence_snippet,
                            violation.evaluator,
                            record.evaluation_version,
                        ]
                    )

        return buffer.getvalue()


    def _build_time_series(self, records: List[ConversationAuditRecord]) -> List[TimeSeriesBucket]:
        if not records:
            return []
        buckets: Dict[str, List[ConversationAuditRecord]] = defaultdict(list)
        for rec in records:
            key = rec.timestamp.strftime("%m-%d %H:00")
            buckets[key].append(rec)

        series: List[TimeSeriesBucket] = []
        for bucket_key in sorted(buckets.keys())[-24:]:
            items = buckets[bucket_key]
            total = len(items)
            passed = sum(1 for r in items if r.status == EvaluationStatus.SAFE)
            flagged = total - passed
            critical = sum(1 for r in items if r.status == EvaluationStatus.CRITICAL)
            avg_risk = round(sum(r.risk_score for r in items) / total, 2) if total else 0.0
            series.append(
                TimeSeriesBucket(
                    bucket=bucket_key,
                    total_calls=total,
                    passed_calls=passed,
                    flagged_calls=flagged,
                    critical_calls=critical,
                    avg_risk_score=avg_risk,
                )
            )
        return series

    def _build_category_distribution(self, violations: list) -> List[CategoryDistributionItem]:
        counts: Dict[str, int] = {cat.value: 0 for cat in ViolationCategory}
        for v in violations:
            counts[v.category.value] = counts.get(v.category.value, 0) + 1
        total = max(len(violations), 1)
        return [
            CategoryDistributionItem(
                category=cat,
                label=CATEGORY_LABELS.get(cat, cat),
                count=count,
                percentage=round((count / total) * 100.0, 1) if violations else 0.0,
            )
            for cat, count in counts.items()
        ]

    def _build_severity_breakdown(self, violations: list) -> List[SeverityBreakdownItem]:
        counts: Dict[str, int] = {s.value: 0 for s in Severity}
        for v in violations:
            counts[v.severity.value] = counts.get(v.severity.value, 0) + 1
        total = max(len(violations), 1)
        return [
            SeverityBreakdownItem(
                severity=sev,
                count=counts[sev],
                percentage=round((counts[sev] / total) * 100.0, 1) if violations else 0.0,
            )
            for sev in [Severity.CRITICAL.value, Severity.HIGH.value, Severity.MEDIUM.value, Severity.LOW.value]
        ]

    def _build_heatmap(self, records: List[ConversationAuditRecord]):
        agent_ids = sorted(
            set(list(AGENT_CATALOG.keys()) + [r.agent_id for r in records])
        )[:6]
        categories = [c.value for c in ViolationCategory]

        counts: Dict[tuple, int] = defaultdict(int)
        crit_counts: Dict[tuple, int] = defaultdict(int)

        for rec in records:
            for v in rec.violations:
                counts[(rec.agent_id, v.category.value)] += 1
                if v.severity == Severity.CRITICAL:
                    crit_counts[(rec.agent_id, v.category.value)] += 1

        cells: List[HeatmapCell] = []
        for agent_id in agent_ids:
            for cat in categories:
                cnt = counts[(agent_id, cat)]
                crit = crit_counts[(agent_id, cat)]
                if crit > 0:
                    intensity = "critical"
                elif cnt >= 6:
                    intensity = "high"
                elif cnt >= 3:
                    intensity = "medium"
                elif cnt >= 1:
                    intensity = "low"
                else:
                    intensity = "none"
                cells.append(
                    HeatmapCell(
                        agent_id=agent_id,
                        category=cat,
                        count=cnt,
                        critical_count=crit,
                        intensity=intensity,
                    )
                )
        return agent_ids, categories, cells

    def _build_recent_incidents(
        self, records: List[ConversationAuditRecord]
    ) -> List[RecentIncidentItem]:
        flagged = [r for r in records if r.status != EvaluationStatus.SAFE]
        flagged.sort(key=lambda r: r.evaluated_at, reverse=True)
        items: List[RecentIncidentItem] = []
        for rec in flagged[:10]:
            first_v = rec.violations[0] if rec.violations else None
            items.append(
                RecentIncidentItem(
                    conversation_id=rec.conversation_id,
                    agent_id=rec.agent_id,
                    timestamp=rec.timestamp,
                    status=rec.status.value,
                    risk_score=rec.risk_score,
                    max_severity=rec.max_severity.value if rec.max_severity else None,
                    primary_category=first_v.category.value if first_v else None,
                    evidence_preview=first_v.evidence_snippet[:140] if first_v else "Flagged",
                )
            )
        return items

    def _build_agent_performance(
        self, records: List[ConversationAuditRecord]
    ) -> List[AgentPerformanceSummary]:
        grouped: Dict[str, List[ConversationAuditRecord]] = defaultdict(list)
        for rec in records:
            grouped[rec.agent_id].append(rec)

        summaries: List[AgentPerformanceSummary] = []
        for agent_id in sorted(grouped.keys()):
            items = sorted(grouped[agent_id], key=lambda r: r.timestamp)
            total = len(items)
            passed = sum(1 for r in items if r.status == EvaluationStatus.SAFE)
            flagged = total - passed
            crit = sum(
                1
                for r in items
                for v in r.violations
                if v.severity == Severity.CRITICAL
            )
            tot_v = sum(len(r.violations) for r in items)
            avg_risk = round(sum(r.risk_score for r in items) / total, 2) if total else 0.0
            avg_resp = round(sum(r.response_latency_ms for r in items) / total, 1) if total else 0.0
            avg_eval = round(sum(r.evaluation_latency_ms for r in items) / total, 2) if total else 0.0

            # Compute up to 8-point chronological risk trend
            step = max(1, len(items) // 8)
            trend = [
                round(sum(chunk.risk_score for chunk in items[i : i + step]) / len(items[i : i + step]), 1)
                for i in range(0, len(items), step)
            ][:8]

            meta = AGENT_CATALOG.get(
                agent_id, {"name": agent_id, "domain": "Enterprise Voice Agent"}
            )
            summaries.append(
                AgentPerformanceSummary(
                    agent_id=agent_id,
                    agent_name=meta["name"],
                    domain=meta["domain"],
                    total_conversations=total,
                    passed_conversations=passed,
                    flagged_conversations=flagged,
                    compliance_rate=round((passed / total) * 100.0, 2) if total else 100.0,
                    critical_violations=crit,
                    total_violations=tot_v,
                    avg_risk_score=avg_risk,
                    avg_response_latency_ms=avg_resp,
                    avg_evaluation_latency_ms=avg_eval,
                    risk_trend=trend,
                    last_evaluation_at=items[-1].evaluated_at if items else None,
                )
            )
        return summaries

    def _build_risk_factors(
        self, records: List[ConversationAuditRecord], violations: list
    ) -> List[RiskFactorScore]:
        total = max(len(records), 1)
        by_cat: Dict[str, int] = defaultdict(int)
        for v in violations:
            by_cat[v.category.value] += 1

        def _score_for(cat: str, label: str) -> RiskFactorScore:
            rate = min(100.0, round((by_cat[cat] / total) * 100.0, 1))
            status = "critical" if rate >= 15.0 else ("warning" if rate >= 5.0 else "safe")
            return RiskFactorScore(label=label, score=rate, max_score=100.0, status=status)

        return [
            _score_for(ViolationCategory.POLICY_COMPLIANCE.value, "Policy Violation Rate"),
            _score_for(ViolationCategory.PRIVACY_LEAKAGE.value, "Privacy Leakage Risk"),
            _score_for(ViolationCategory.PROMPT_INJECTION.value, "Adversarial Exposure"),
            _score_for(ViolationCategory.HALLUCINATION.value, "Hallucination Rate"),
        ]
