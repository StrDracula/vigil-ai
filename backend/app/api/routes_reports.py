"""Audit Reports generation and CSV export endpoints."""

from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from app.api.deps import get_analytics_service, get_repos
from app.core.auth import require_admin
from app.core.config import get_settings
from app.core.exceptions import CSVExportLimitError
from app.database.repositories import RepositoryContainer
from app.services.analytics_service import AnalyticsService

router = APIRouter(
    prefix="/api/v1/reports",
    tags=["Audit Reports"],
    dependencies=[Depends(require_admin)],
)


@router.get("/export")
async def export_audit_csv(
    agent_id: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=5000, ge=1),
    analytics: AnalyticsService = Depends(get_analytics_service),
):
    """Generate and download a CSV audit report from live MongoDB records."""
    if limit > get_settings().max_csv_export_rows:
        raise HTTPException(status_code=413, detail="CSV export exceeds the configured row limit.")
    try:
        csv_body = await analytics.generate_csv_report(
            agent_id=agent_id,
            category=category,
            severity=severity,
            status=status,
            limit=limit,
        )
    except CSVExportLimitError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    filename = f"vigil-ai-audit-report-{stamp}.csv"
    return Response(
        content=csv_body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/summary")
async def report_summary(
    agent_id: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    repos: RepositoryContainer = Depends(get_repos),
):
    """Preview counts and sample rows matching current report filters."""
    records, total = await repos.conversations.list_conversations(
        agent_id=agent_id,
        category=category,
        severity=severity,
        status=status,
        page=1,
        page_size=25,
    )
    preview_rows = []
    for rec in records:
        if not rec.violations:
            preview_rows.append(
                {
                    "conversation_id": rec.conversation_id,
                    "agent_id": rec.agent_id,
                    "evaluated_at": rec.evaluated_at.isoformat(),
                    "status": rec.status.value,
                    "risk_score": rec.risk_score,
                    "category": "none",
                    "severity": "none",
                    "evidence": "No violations detected",
                }
            )
        else:
            for v in rec.violations:
                if category and v.category.value != category:
                    continue
                if severity and v.severity.value != severity:
                    continue
                preview_rows.append(
                    {
                        "conversation_id": rec.conversation_id,
                        "agent_id": rec.agent_id,
                        "evaluated_at": rec.evaluated_at.isoformat(),
                        "status": rec.status.value,
                        "risk_score": rec.risk_score,
                        "category": v.category.value,
                        "severity": v.severity.value,
                        "evidence": v.evidence_snippet,
                    }
                )
    return {
        "matching_conversations": total,
        "preview_rows": preview_rows[:50],
    }
