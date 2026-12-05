"""Pydantic models for safety violations and deterministic risk calculation."""

from datetime import datetime
from typing import Dict, List, Optional
from pydantic import BaseModel, Field, field_validator

from app.models.enums import EvaluatorType, Severity, ViolationCategory


class ViolationRecord(BaseModel):
    """Individual traceable safety or policy violation."""

    violation_id: str = Field(..., min_length=3)
    conversation_id: str = Field(..., min_length=3)
    category: ViolationCategory
    severity: Severity
    evidence_snippet: str = Field(..., min_length=1)
    explanation: str = Field(..., min_length=5)
    detected_at: datetime
    evaluator: str = Field(..., min_length=2)
    evaluator_type: EvaluatorType = EvaluatorType.DETERMINISTIC_RULE
    turn_index: Optional[int] = None
    speaker: Optional[str] = None
    policy_id: Optional[str] = None
    policy_version: Optional[int] = None
    rule_id: Optional[str] = None

    @field_validator("evidence_snippet", "explanation")
    @classmethod
    def ensure_traceable_non_empty(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("Violations must include non-empty traceable evidence and explanation.")
        return value.strip()


class RiskContribution(BaseModel):
    """Line-item contribution to the deterministic conversation risk score."""

    violation_id: str
    category: ViolationCategory
    severity: Severity
    base_weight: float
    category_multiplier: float
    diminishing_factor: float
    contribution: float


class RiskCalculationResult(BaseModel):
    """Transparent, reproducible risk score output."""

    total_score: float = Field(..., ge=0.0, le=100.0)
    raw_score: float = Field(..., ge=0.0)
    formula_version: str = "risk-v1.0"
    category_subtotals: Dict[str, float] = Field(default_factory=dict)
    contributions: List[RiskContribution] = Field(default_factory=list)
