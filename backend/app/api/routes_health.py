"""Health check, readiness, and Prometheus metrics endpoints."""

import asyncio
from datetime import datetime, timezone
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.monitoring.metrics import metrics_registry

router = APIRouter(tags=["Monitoring"])


@router.get("/livez")
async def liveness_check():
    """Process liveness; intentionally independent of external dependencies."""
    return {"status": "alive"}


@router.get("/readyz")
@router.get("/health")
async def readiness_check(request: Request):
    """Readiness requires completed startup and a transaction-capable MongoDB."""
    settings = get_settings()
    startup_complete = getattr(request.app.state, "startup_complete", False)
    mongo_manager = getattr(request.app.state, "mongo_manager", None)
    mongo_ok = False
    if startup_complete and mongo_manager is not None:
        probe = getattr(mongo_manager, "check_readiness", None) or getattr(mongo_manager, "ping", None)
        if probe is not None:
            try:
                mongo_ok = await asyncio.wait_for(probe(), timeout=3.0)
            except Exception:
                mongo_ok = False

    body = {
        "status": "healthy" if mongo_ok else "degraded",
        "service": settings.app_name,
        "version": settings.app_version,
        "evaluation_engine_version": settings.evaluation_engine_version,
        "database": "connected" if mongo_ok else "disconnected",
        "initialized": bool(startup_complete),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    return body if mongo_ok else JSONResponse(status_code=503, content=body)


@router.get("/metrics")
async def prometheus_metrics():
    """Expose Prometheus-compatible telemetry."""
    payload = metrics_registry.export_prometheus()
    return Response(content=payload, media_type="text/plain; version=0.0.4; charset=utf-8")

