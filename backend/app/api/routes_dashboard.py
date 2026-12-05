"""Executive Overview Dashboard and Agent Performance Monitoring endpoints."""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import get_analytics_service
from app.core.auth import require_authenticated
from app.models.dashboard import AgentPerformanceSummary, DashboardOverviewResponse
from app.services.analytics_service import AnalyticsService

router = APIRouter(
    prefix="/api/v1",
    tags=["Analytics & Agents"],
    dependencies=[Depends(require_authenticated)],
)


@router.get("/dashboard/overview", response_model=DashboardOverviewResponse)
async def get_dashboard_overview(
    is_simulated: Optional[bool] = Query(default=None),
    analytics: AnalyticsService = Depends(get_analytics_service),
):
    """Return real-time aggregated metrics from persisted MongoDB audit records."""
    return await analytics.get_dashboard_overview(is_simulated=is_simulated)


@router.get("/agents", response_model=List[AgentPerformanceSummary])
async def list_agents_performance(
    agent_id: Optional[str] = Query(default=None),
    analytics: AnalyticsService = Depends(get_analytics_service),
):
    """Return safety and latency metrics grouped by voice agent."""
    return await analytics.get_agent_performance(agent_id=agent_id)


@router.get("/agents/{agent_id}", response_model=AgentPerformanceSummary)
async def get_agent_detail(
    agent_id: str,
    analytics: AnalyticsService = Depends(get_analytics_service),
):
    """Return performance summary for a specific voice agent."""
    items = await analytics.get_agent_performance(agent_id=agent_id)
    if not items:
        raise HTTPException(status_code=404, detail=f"No evaluations found for agent '{agent_id}'.")
    return items[0]
