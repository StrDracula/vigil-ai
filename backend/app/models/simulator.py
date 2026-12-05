"""Pydantic models for the synthetic workload simulator."""

from datetime import datetime
from typing import Dict, Optional
from pydantic import BaseModel, Field


class SimulationRequest(BaseModel):
    """Configuration for executing a synthetic voice-call workload batch."""

    total_conversations: int = Field(default=500, ge=1, le=100000)
    violation_rate: float = Field(default=0.18, ge=0.0, le=1.0)
    critical_ratio: float = Field(default=0.22, ge=0.0, le=1.0)
    persist_records: bool = Field(
        default=True,
        description=(
            "If true, persist evaluated conversations (recommended up to 5,000 in interactive runs). "
            "For 100k benchmark stress runs, set false to benchmark pipeline throughput without bloating Mongo."
        ),
    )
    concurrency: int = Field(default=16, ge=1, le=64)
    label: str = Field(default="Workload Simulation", max_length=120)


class SimulationJobRecord(BaseModel):
    """Status and benchmark metrics for a simulation job."""

    job_id: str
    label: str
    status: str  # queued | running | completed | failed
    total_requested: int
    processed_count: int = 0
    passed_count: int = 0
    flagged_count: int = 0
    critical_count: int = 0
    failed_count: int = 0
    violation_rate_target: float
    persist_records: bool
    elapsed_seconds: float = 0.0
    measured_throughput_cps: float = 0.0
    projected_daily_capacity: int = 0
    status_breakdown: Dict[str, int] = Field(default_factory=dict)
    created_at: datetime
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None
