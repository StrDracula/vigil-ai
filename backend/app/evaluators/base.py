"""Base evaluator interfaces and extension contracts for future ML/LLM evaluators."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional
import uuid

from app.models.conversation import NormalizedTranscript
from app.models.enums import EvaluatorType, Severity, ViolationCategory
from app.models.policy import PolicyRecord
from app.models.violation import ViolationRecord


@dataclass
class EvaluationContext:
    """Immutable context passed to each parallel safety evaluator."""

    transcript: NormalizedTranscript
    active_policies: List[PolicyRecord]
    evaluated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    evaluation_version: str = "vigil-engine-v1.0.0"


@dataclass
class EvaluatorResult:
    """Standardized output returned by every evaluator."""

    evaluator_name: str
    evaluator_type: EvaluatorType
    violations: List[ViolationRecord] = field(default_factory=list)
    triggered_policy_ids: List[str] = field(default_factory=list)
    evaluated_policy_ids: List[str] = field(default_factory=list)
    metadata: Dict[str, str] = field(default_factory=dict)


class BaseSafetyEvaluator(ABC):
    """Abstract base interface implemented by all VIGIL AI safety evaluators."""

    evaluator_name: str
    evaluator_type: EvaluatorType = EvaluatorType.DETERMINISTIC_RULE
    version: str = "1.0.0"

    @abstractmethod
    async def evaluate(self, context: EvaluationContext) -> EvaluatorResult:
        """Execute safety evaluation against a normalized transcript."""

    @staticmethod
    def build_violation(
        conversation_id: str,
        category: ViolationCategory,
        severity: Severity,
        evidence_snippet: str,
        explanation: str,
        evaluator_name: str,
        evaluator_type: EvaluatorType,
        detected_at: datetime,
        turn_index: Optional[int] = None,
        speaker: Optional[str] = None,
        policy_id: Optional[str] = None,
        policy_version: Optional[int] = None,
        rule_id: Optional[str] = None,
    ) -> ViolationRecord:
        """Construct a traceable ViolationRecord enforcing non-empty evidence."""
        snippet = evidence_snippet.strip()
        if not snippet:
            snippet = "[empty snippet fallback prevented]"
        return ViolationRecord(
            violation_id=f"vio-{uuid.uuid4().hex[:12]}",
            conversation_id=conversation_id,
            category=category,
            severity=severity,
            evidence_snippet=snippet[:500],
            explanation=explanation.strip(),
            detected_at=detected_at,
            evaluator=evaluator_name,
            evaluator_type=evaluator_type,
            turn_index=turn_index,
            speaker=speaker,
            policy_id=policy_id,
            policy_version=policy_version,
            rule_id=rule_id,
        )


class MLClassifierEvaluatorInterface(BaseSafetyEvaluator, ABC):
    """
    Extension contract for future supervised ML / embedding safety classifiers.

    V1 intentionally uses deterministic rules only and does NOT claim semantic
    classification where no model weights are deployed.
    """

    evaluator_type: EvaluatorType = EvaluatorType.ML_CLASSIFIER
    model_artifact_uri: str = ""
    confidence_threshold: float = 0.75


class LLMJudgeEvaluatorInterface(BaseSafetyEvaluator, ABC):
    """
    Extension contract for future LLM-as-a-Judge semantic evaluators.

    Implementations may integrate local open-weight models or external endpoints
    behind strict latency budgets and fallback policies.
    """

    evaluator_type: EvaluatorType = EvaluatorType.LLM_JUDGE
    prompt_template_version: str = "v1"
