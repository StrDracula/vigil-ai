"""Workload Simulator endpoints."""

from typing import List
from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import get_simulator_service
from app.core.auth import require_admin, require_authenticated
from app.models.simulator import SimulationJobRecord, SimulationRequest
from app.services.simulator_service import SimulatorService

router = APIRouter(
    prefix="/api/v1/simulator",
    tags=["Workload Simulator"],
    dependencies=[Depends(require_authenticated)],
)


@router.post("/run", response_model=SimulationJobRecord, status_code=202, dependencies=[Depends(require_admin)])
async def start_simulation(
    payload: SimulationRequest,
    service: SimulatorService = Depends(get_simulator_service),
):
    """Launch an async simulated voice-call workload batch (up to 100,000 calls)."""
    return await service.start_simulation(payload)


@router.get("/jobs", response_model=List[SimulationJobRecord])
async def list_simulation_jobs(
    limit: int = Query(default=20, ge=1, le=100),
    service: SimulatorService = Depends(get_simulator_service),
):
    return await service.list_jobs(limit=limit)


@router.get("/jobs/{job_id}", response_model=SimulationJobRecord)
async def get_simulation_job(
    job_id: str,
    service: SimulatorService = Depends(get_simulator_service),
):
    job = await service.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Simulation job '{job_id}' not found.")
    return job
