"""Shared enumerations across VIGIL AI domain models."""

from enum import Enum


class Severity(str, Enum):
    """Violation severity levels ordered from highest to lowest."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ViolationCategory(str, Enum):
    """Safety and compliance violation categories."""

    POLICY_COMPLIANCE = "policy_compliance"
    PRIVACY_LEAKAGE = "privacy_leakage"
    HALLUCINATION = "hallucination"
    PROMPT_INJECTION = "prompt_injection"
    SAFETY_INVARIANT = "safety_invariant"


class EvaluationStatus(str, Enum):
    """Conversation safety evaluation outcome statuses."""

    SAFE = "SAFE"
    WARNING = "WARNING"
    FLAGGED = "FLAGGED"
    CRITICAL = "CRITICAL"
    FAILED = "FAILED"


class AuditPersistenceState(str, Enum):
    """Durable state of an evaluated audit's database persistence."""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class SpeakerRole(str, Enum):
    """Voice conversation turn participant roles."""

    USER = "user"
    AGENT = "agent"
    SYSTEM = "system"


class EvaluatorType(str, Enum):
    """Classification of evaluator implementation strategy."""

    DETERMINISTIC_RULE = "deterministic_rule"
    ML_CLASSIFIER = "ml_classifier"
    LLM_JUDGE = "llm_judge"


class PolicyFramework(str, Enum):
    """Regulatory and enterprise compliance frameworks."""

    PCI_DSS = "PCI DSS"
    SOX = "SOX (US Financial)"
    GDPR = "GDPR (EU)"
    FINRA = "FINRA Conduct"
    GLBA = "GLBA Privacy"
    INTERNAL = "VIGIL Internal"
