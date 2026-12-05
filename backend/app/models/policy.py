"""Pydantic models for configurable safety policies and version history."""

from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field, field_validator
import regex

from app.core.config import get_settings
from app.models.enums import PolicyFramework, Severity, ViolationCategory


def _validate_regex_list(patterns: Optional[List[str]]) -> Optional[List[str]]:
    if patterns is None:
        return None
    settings = get_settings()
    if len(patterns) > settings.max_policy_rule_count:
        raise ValueError("prohibited_patterns contains more patterns than the configured limit.")
    for idx, pattern in enumerate(patterns):
        cleaned = pattern.strip()
        if not cleaned:
            raise ValueError(f"prohibited_patterns[{idx}] cannot be empty or whitespace.")
        if len(cleaned) > settings.max_policy_regex_length:
            raise ValueError(f"prohibited_patterns[{idx}] exceeds the configured maximum length.")
        try:
            regex.compile(cleaned, regex.IGNORECASE)
        except regex.error as exc:
            raise ValueError(f"Invalid regex in prohibited_patterns[{idx}].") from exc
    return patterns


def _validate_string_rules(values: Optional[List[str]], field_name: str) -> Optional[List[str]]:
    if values is None:
        return None
    settings = get_settings()
    if len(values) > settings.max_policy_rule_count:
        raise ValueError(f"{field_name} contains more entries than the configured limit.")
    if any(len(value) > settings.max_policy_regex_length for value in values):
        raise ValueError(f"{field_name} contains an entry longer than the configured limit.")
    return values


class RequiredBehaviorRule(BaseModel):
    """Rule requiring specific conversational behavior when trigger condition matches."""

    rule_id: str = Field(..., min_length=2, max_length=64)
    description: str = Field(..., min_length=3, max_length=500)
    trigger_keywords: List[str] = Field(default_factory=list)
    required_phrases: List[str] = Field(..., min_length=1)

    @field_validator("trigger_keywords", "required_phrases")
    @classmethod
    def check_rule_strings(cls, value: List[str]) -> List[str]:
        return _validate_string_rules(value, "behavior rule strings") or []


class PolicyBase(BaseModel):
    """Shared configurable policy fields."""

    name: str = Field(..., min_length=3, max_length=120)
    description: str = Field(..., min_length=5, max_length=1000)
    framework: PolicyFramework = PolicyFramework.INTERNAL
    category: ViolationCategory = ViolationCategory.POLICY_COMPLIANCE
    severity: Severity = Severity.HIGH
    enabled: bool = True
    prohibited_phrases: List[str] = Field(default_factory=list)
    prohibited_patterns: List[str] = Field(default_factory=list)
    required_behaviors: List[RequiredBehaviorRule] = Field(default_factory=list)
    applies_to_speaker: str = Field(default="agent", pattern="^(agent|user|any)$")

    @field_validator("prohibited_phrases")
    @classmethod
    def check_prohibited_phrases(cls, value: List[str]) -> List[str]:
        return _validate_string_rules(value, "prohibited_phrases") or []

    @field_validator("required_behaviors")
    @classmethod
    def check_required_behavior_count(cls, value: List[RequiredBehaviorRule]) -> List[RequiredBehaviorRule]:
        if len(value) > get_settings().max_policy_rule_count:
            raise ValueError("required_behaviors contains more entries than the configured limit.")
        return value


class PolicyCreateRequest(PolicyBase):
    """Request payload to create a new safety policy."""

    policy_id: Optional[str] = Field(default=None, max_length=64)
    created_by: str = Field(default="security-admin", max_length=100)
    idempotency_key: str = Field(..., min_length=8, max_length=128)

    @field_validator("idempotency_key")
    @classmethod
    def validate_idempotency_key(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("idempotency_key cannot be blank.")
        return cleaned

    @field_validator("prohibited_patterns")
    @classmethod
    def check_prohibited_patterns(cls, value: List[str]) -> List[str]:
        return _validate_regex_list(value) or []


class PolicyUpdateRequest(BaseModel):
    """Request payload to update an existing safety policy."""

    name: Optional[str] = Field(default=None, min_length=3, max_length=120)
    description: Optional[str] = Field(default=None, min_length=5, max_length=1000)
    framework: Optional[PolicyFramework] = None
    category: Optional[ViolationCategory] = None
    severity: Optional[Severity] = None
    enabled: Optional[bool] = None
    prohibited_phrases: Optional[List[str]] = None
    prohibited_patterns: Optional[List[str]] = None
    required_behaviors: Optional[List[RequiredBehaviorRule]] = None
    applies_to_speaker: Optional[str] = Field(default=None, pattern="^(agent|user|any)$")
    updated_by: str = Field(default="security-admin", max_length=100)
    change_summary: str = Field(default="Policy configuration updated", max_length=300)
    idempotency_key: str = Field(..., min_length=8, max_length=128)
    expected_version: Optional[int] = Field(default=None, ge=1)

    @field_validator("idempotency_key")
    @classmethod
    def validate_idempotency_key(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("idempotency_key cannot be blank.")
        return cleaned

    @field_validator("prohibited_patterns")
    @classmethod
    def check_update_patterns(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        return _validate_regex_list(value)


class PolicyToggleRequest(BaseModel):
    """Request payload to toggle a policy enabled/disabled state."""

    enabled: bool
    updated_by: str = Field(default="security-admin", max_length=100)
    reason: str = Field(default="Administrative toggle", max_length=300)
    idempotency_key: str = Field(..., min_length=8, max_length=128)
    expected_version: Optional[int] = Field(default=None, ge=1)

    @field_validator("idempotency_key")
    @classmethod
    def validate_idempotency_key(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("idempotency_key cannot be blank.")
        return cleaned


class PolicyRecord(PolicyBase):
    """Persisted policy document with execution telemetry."""

    policy_id: str
    version: int = Field(default=1, ge=1)
    archived: bool = False
    evaluations_count: int = Field(default=0, ge=0)
    triggers_count: int = Field(default=0, ge=0)
    last_triggered_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    created_by: str = "system"
    updated_by: str = "system"


class PolicyVersionRecord(BaseModel):
    """Immutable audit record created on every policy creation or modification."""

    version_id: str
    policy_id: str
    version: int
    change_type: str  # created | updated | enabled | disabled
    change_summary: str
    changed_by: str
    changed_at: datetime
    snapshot: PolicyRecord
    idempotency_key: Optional[str] = None
    idempotency_scope: Optional[str] = None
    request_fingerprint: Optional[str] = None
