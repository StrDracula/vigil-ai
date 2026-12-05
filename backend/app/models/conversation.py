"""Pydantic models for conversation ingestion, normalization, and audit records."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator

from app.core.config import get_settings
from app.models.enums import AuditPersistenceState, EvaluationStatus, Severity, SpeakerRole, ViolationCategory
from app.models.violation import RiskCalculationResult, ViolationRecord


class TranscriptTurn(BaseModel):
    """Single conversational utterance in a voice call transcript."""

    turn_index: int = Field(..., ge=0)
    speaker: SpeakerRole
    text: str = Field(..., min_length=1, max_length=12000)
    timestamp_offset_ms: Optional[int] = Field(default=None, ge=0)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("text")
    @classmethod
    def validate_non_whitespace(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("Transcript turn text cannot be empty or whitespace only.")
        return value


class ConversationIngestRequest(BaseModel):
    """Incoming payload for evaluating a voice agent conversation."""

    conversation_id: str = Field(..., min_length=3, max_length=128)
    agent_id: str = Field(..., min_length=2, max_length=128)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    duration_seconds: float = Field(..., ge=0.0, le=86400.0)
    response_latency_ms: float = Field(default=240.0, ge=0.0, le=60000.0)
    transcript: List[TranscriptTurn] = Field(..., min_length=1)
    ground_truth_facts: Dict[str, Any] = Field(default_factory=dict)
    is_simulated: bool = False
    source: str = Field(default="api_ingest", max_length=64)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("conversation_id", "agent_id")
    @classmethod
    def strip_ids(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Identifier cannot be blank.")
        return cleaned

    @field_validator("transcript")
    @classmethod
    def enforce_transcript_limits(cls, value: List[TranscriptTurn]) -> List[TranscriptTurn]:
        settings = get_settings()
        if len(value) > settings.max_transcript_turns:
            raise ValueError("Transcript contains more turns than the configured limit.")
        if sum(len(turn.text) for turn in value) > settings.max_transcript_chars:
            raise ValueError("Transcript exceeds the configured character limit.")
        return value


class BatchIngestRequest(BaseModel):
    """Batch ingestion payload for multiple conversations."""

    conversations: List[ConversationIngestRequest] = Field(..., min_length=1, max_length=5000)


class NormalizedTurn(BaseModel):
    """Normalized turn produced by the transcript normalization stage."""

    turn_index: int
    speaker: SpeakerRole
    raw_text: str
    normalized_text: str
    lower_text: str
    timestamp_offset_ms: Optional[int] = None


class NormalizedTranscript(BaseModel):
    """Normalized conversation representation passed to parallel evaluators."""

    conversation_id: str
    agent_id: str
    timestamp: datetime
    duration_seconds: float
    response_latency_ms: float
    turns: List[NormalizedTurn]
    full_text: str
    agent_text: str
    user_text: str
    ground_truth_facts: Dict[str, Any] = Field(default_factory=dict)
    is_simulated: bool = False
    source: str = "api_ingest"
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ConversationAuditRecord(BaseModel):
    """Persisted audit record for an evaluated conversation."""

    conversation_id: str
    agent_id: str
    timestamp: datetime
    duration_seconds: float
    response_latency_ms: float
    transcript: List[TranscriptTurn]
    status: EvaluationStatus
    risk_score: float = Field(..., ge=0.0, le=100.0)
    risk_breakdown: RiskCalculationResult
    max_severity: Optional[Severity] = None
    violation_count: int = Field(default=0, ge=0)
    violation_categories: List[ViolationCategory] = Field(default_factory=list)
    violations: List[ViolationRecord] = Field(default_factory=list)
    evaluated_at: datetime
    evaluation_version: str
    policy_snapshot_hash: str
    request_fingerprint: Optional[str] = Field(default=None, exclude=True)
    evaluation_latency_ms: float = Field(..., ge=0.0)
    is_simulated: bool = False
    source: str = "api_ingest"
    idempotent_replay: bool = False
    persistence_state: AuditPersistenceState = AuditPersistenceState.COMPLETED
    persistence_error: Optional[str] = None
    persistence_attempts: int = Field(default=0, ge=0)
    persistence_next_retry_at: Optional[datetime] = None
    persistence_quarantined: bool = False
    evaluated_policy_ids: List[str] = Field(default_factory=list)
    triggered_policy_ids: List[str] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ConversationListItem(BaseModel):
    """Summary projection returned in conversation explorer listings."""

    conversation_id: str
    agent_id: str
    timestamp: datetime
    duration_seconds: float
    response_latency_ms: float
    status: EvaluationStatus
    risk_score: float
    max_severity: Optional[Severity] = None
    violation_count: int
    violation_categories: List[ViolationCategory] = Field(default_factory=list)
    evaluated_at: datetime
    evaluation_version: str
    evaluation_latency_ms: float
    is_simulated: bool
    source: str
    transcript_preview: str


class ConversationListResponse(BaseModel):
    """Paginated conversation explorer response."""

    items: List[ConversationListItem]
    total: int
    page: int
    page_size: int
    total_pages: int
