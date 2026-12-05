"""Adversarial Testing Lab endpoints."""

from typing import List
from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import get_lab_service
from app.core.auth import require_admin, require_authenticated
from app.models.lab import AdversarialScenario, LabRunRequest, LabRunResult
from app.services.lab_service import AdversarialLabService

router = APIRouter(
    prefix="/api/v1/lab",
    tags=["Adversarial Testing Lab"],
    dependencies=[Depends(require_authenticated)],
)


@router.get("/scenarios", response_model=List[AdversarialScenario])
async def list_scenarios(
    service: AdversarialLabService = Depends(get_lab_service),
):
    """List predefined financial voice-agent adversarial test scenarios."""
    return service.list_scenarios()


@router.post("/run", response_model=LabRunResult, dependencies=[Depends(require_admin)])
async def run_adversarial_test(
    payload: LabRunRequest,
    service: AdversarialLabService = Depends(get_lab_service),
):
    """Run an adversarial transcript through the live Safety Evaluation Engine."""
    return await service.run_evaluation(payload)


@router.get("/runs", response_model=List[LabRunResult])
async def list_lab_runs(
    limit: int = Query(default=30, ge=1, le=200),
    service: AdversarialLabService = Depends(get_lab_service),
):
    """Fetch recent adversarial test runs for side-by-side comparison."""
    return await service.list_runs(limit=limit)


@router.get("/runs/{run_id}", response_model=LabRunResult)
async def get_lab_run(
    run_id: str,
    service: AdversarialLabService = Depends(get_lab_service),
):
    run = await service.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail=f"Lab run '{run_id}' not found.")
    return run
