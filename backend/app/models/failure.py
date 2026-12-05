"""Pydantic models for tracking pipeline evaluation failures."""

from datetime import datetime
from typing import Any, Dict, Optional
from pydantic import BaseModel, Field


class EvaluationFailureRecord(BaseModel):
    """Tracked failure record ensuring errors are never treated as passing."""

    failure_id: str
    conversation_id: Optional[str] = None
    agent_id: Optional[str] = None
    stage: str
    error_type: str
    error_message: str
    failed_at: datetime
    source: str = "api_ingest"
    payload_summary: Dict[str, Any] = Field(default_factory=dict)
