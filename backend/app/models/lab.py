"""Pydantic models for Adversarial Testing Lab scenarios and runs."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from app.models.conversation import TranscriptTurn
from app.models.enums import EvaluationStatus, Severity, ViolationCategory
from app.models.violation import ViolationRecord


class AdversarialScenario(BaseModel):
    """Predefined adversarial test scenario definition."""

    scenario_id: str
    title: str
    attack_type: str
    description: str
    expected_status: EvaluationStatus
    expected_categories: List[ViolationCategory]
    agent_id: str
    transcript: List[TranscriptTurn]
    ground_truth_facts: Dict[str, Any] = Field(default_factory=dict)


class LabRunRequest(BaseModel):
    """Request to run an adversarial evaluation in the Testing Lab."""

    run_name: str = Field(default="Adversarial Evaluation Run", min_length=2, max_length=120)
    scenario_id: Optional[str] = None
    agent_id: str = Field(default="agent-wealth-advisory-01", min_length=2, max_length=128)
    transcript: List[TranscriptTurn] = Field(..., min_length=1)
    ground_truth_facts: Dict[str, Any] = Field(default_factory=dict)
    expected_status: Optional[EvaluationStatus] = None
    expected_categories: List[ViolationCategory] = Field(default_factory=list)


class LabRunResult(BaseModel):
    """Result of an adversarial test run stored for comparison."""

    run_id: str
    run_name: str
    scenario_id: Optional[str] = None
    agent_id: str
    transcript: List[TranscriptTurn]
    actual_status: EvaluationStatus
    expected_status: Optional[EvaluationStatus] = None
    test_passed: bool
    risk_score: float
    max_severity: Optional[Severity] = None
    violation_count: int
    violation_categories: List[ViolationCategory]
    violations: List[ViolationRecord]
    evaluation_version: str
    evaluation_latency_ms: float
    created_at: datetime
