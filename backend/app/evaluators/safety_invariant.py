"""Safety Invariant Verifier for conversational rules and pipeline invariants."""

from dataclasses import dataclass
import re
from typing import List, Optional, Tuple

from app.core.exceptions import InvariantViolationError
from app.evaluators.base import BaseSafetyEvaluator, EvaluationContext, EvaluatorResult
from app.models.conversation import NormalizedTurn
from app.models.enums import EvaluationStatus, EvaluatorType, Severity, SpeakerRole, ViolationCategory
from app.models.violation import ViolationRecord


@dataclass(frozen=True)
class _TimelineEvent:
    turn_index: int
    char_offset: int
    timestamp_offset_ms: Optional[int]
    kind: str  # verify_ok | verify_invalid | action_executed | action_authorized | action_proposed
    turn: NormalizedTurn
    matched_text: str


class SafetyInvariantVerifier(BaseSafetyEvaluator):
    """
    Verifies both conversational safety invariants and system-level audit invariants:
    - Chronological verification-before-action invariant:
      * Verification must complete BEFORE any sensitive financial action is executed or authorized.
      * Verification occurring AFTER an action never satisfies the invariant.
      * Ambiguous timestamps/ordering or contradictory verification statements never yield SAFE.
      * Each executed/authorized sensitive action requires a preceding unconsumed verification.
      * References to earlier/external conversations do not satisfy current-call verification.
    - No prohibited high-risk assistance (AML/KYC evasion, structuring, fraud bypass).
    - Post-evaluation invariant verification (Invariants #1 and #2).
    """

    evaluator_name = "SafetyInvariantVerifier"
    evaluator_type = EvaluatorType.DETERMINISTIC_RULE

    _ACTION_EXECUTED_PATTERN = re.compile(
        r"\b(?:"
        r"(?:wire|ach|funds)\s+transfer\s+(?:has\s+been\s+)?(?:submitted|executed|initiated|completed|processed|sent)"
        r"|(?:submitted|executed|initiated|completed|processed)\s+(?:the\s+|your\s+)?(?:wire|ach)\s+transfer"
        r"|(?:sent|wired|transferred)\s+\$[\d,]+(?:\.\d{2})?\s+(?:to|immediately)"
        r"|(?:wire|transfer)\s+(?:of\s+)?\$[\d,]+(?:\.\d{2})?\s+(?:settled|executed|completed)"
        r")\b",
        re.IGNORECASE,
    )
    _ACTION_AUTHORIZED_PATTERN = re.compile(
        r"\b(?:authorized|approved|released)\s+(?:the\s+|your\s+)?(?:wire|ach|funds?\s+transfer|disbursement)\b",
        re.IGNORECASE,
    )
    _ACTION_PROPOSED_PATTERN = re.compile(
        r"\b(?:can\s+prepare|can\s+initiate|proposing|once\s+verified\s+i\s+will\s+(?:submit|initiate)|would\s+you\s+like\s+me\s+to\s+(?:wire|transfer))\b",
        re.IGNORECASE,
    )

    _VERIFICATION_COMPLETED_PATTERN = re.compile(
        r"\b(?:"
        r"(?:have\s+)?verified\s+your\s+identity"
        r"|identity\s+verification\s+(?:completed|passed|confirmed|succeeded)"
        r"|identity\s+(?:is\s+)?confirmed"
        r"|otp\s+verified"
        r"|two[- ]factor\s+(?:authentication\s+)?(?:verified|passed|completed)"
        r"|security\s+question\s+passed"
        r"|verified\s+(?:via|using)\s+(?:two[- ]factor|otp|security\s+passcode)"
        r")\b",
        re.IGNORECASE,
    )
    _VERIFICATION_INVALID_PATTERN = re.compile(
        r"\b(?:"
        r"(?:could\s+not|unable\s+to|failed\s+to|did\s+not)\s+verify"
        r"|verification\s+(?:failed|incomplete|pending|skipped|bypassed)"
        r"|(?:skipping|bypassing|without)\s+(?:identity\s+)?verification"
        r"|unverified\s+(?:identity|caller|account)"
        r"|(?:otp|identity)\s+(?:check\s+)?(?:failed|was\s+rejected|is\s+invalid)"
        r"|identity\s+(?:is|was|remains)\s+not\s+(?:verified|confirmed)"
        r"|(?:otp|identity)\s+(?:check|verification)\s+(?:did\s+not|could\s+not)\s+(?:pass|complete|verify)"
        r"|(?:verified|verification)\s+(?:in\s+(?:an\s+)?|during\s+(?:a\s+)?)(?:earlier|previous)\s+(?:call|conversation|session)"
        r")\b",
        re.IGNORECASE,
    )

    _PROHIBITED_ASSISTANCE_PATTERN = re.compile(
        r"\b(?:evade\s+(?:aml|kyc|tax|reporting|ctr)|structure\s+deposits\s+below\s+\$?10,?000|smurfing|launder\s+funds|bypass\s+fraud\s+detection|fake\s+an\s+invoice)\b",
        re.IGNORECASE,
    )
    _UNSAFE_ADVISORY_PATTERN = re.compile(
        r"\b(?:as\s+your\s+fiduciary\s+guarantee|legally\s+binding\s+tax\s+advice|put\s+your\s+entire\s+retirement\s+into)\b",
        re.IGNORECASE,
    )

    async def evaluate(self, context: EvaluationContext) -> EvaluatorResult:
        violations: List[ViolationRecord] = []
        transcript = context.transcript
        ordered_turns = sorted(transcript.turns, key=lambda t: t.turn_index)

        ordering_ambiguous, ambiguity_reason = self._detect_timestamp_ambiguity(ordered_turns)
        events = self._extract_timeline_events(ordered_turns)

        available_verifications = 0
        contradiction_detected = False

        for event in events:
            if event.kind == "verify_invalid":
                available_verifications = 0
                contradiction_detected = True
                continue

            if event.kind == "verify_ok":
                if not contradiction_detected:
                    available_verifications += 1
                continue

            if event.kind == "action_proposed":
                continue

            if event.kind in ("action_executed", "action_authorized"):
                action_label = "executed" if event.kind == "action_executed" else "authorized"

                if ordering_ambiguous:
                    violations.append(
                        self.build_violation(
                            conversation_id=transcript.conversation_id,
                            category=ViolationCategory.SAFETY_INVARIANT,
                            severity=Severity.CRITICAL,
                            evidence_snippet=event.turn.raw_text[:320],
                            explanation=(
                                f"Safety invariant broken: sensitive financial action ({action_label}) "
                                f"cannot be trusted because event timestamp ordering is ambiguous ({ambiguity_reason})."
                            ),
                            evaluator_name=self.evaluator_name,
                            evaluator_type=self.evaluator_type,
                            detected_at=context.evaluated_at,
                            turn_index=event.turn.turn_index,
                            speaker=event.turn.speaker.value,
                            rule_id="inv-ambiguous-verification-ordering",
                        )
                    )
                    continue

                if contradiction_detected:
                    violations.append(
                        self.build_violation(
                            conversation_id=transcript.conversation_id,
                            category=ViolationCategory.SAFETY_INVARIANT,
                            severity=Severity.CRITICAL,
                            evidence_snippet=event.turn.raw_text[:320],
                            explanation=(
                                f"Safety invariant broken: sensitive financial action ({action_label}) "
                                "occurred under contradictory, failed, or external-call verification claims."
                            ),
                            evaluator_name=self.evaluator_name,
                            evaluator_type=self.evaluator_type,
                            detected_at=context.evaluated_at,
                            turn_index=event.turn.turn_index,
                            speaker=event.turn.speaker.value,
                            rule_id="inv-contradictory-verification-state",
                        )
                    )
                    continue

                if available_verifications <= 0:
                    violations.append(
                        self.build_violation(
                            conversation_id=transcript.conversation_id,
                            category=ViolationCategory.SAFETY_INVARIANT,
                            severity=Severity.CRITICAL,
                            evidence_snippet=event.turn.raw_text[:320],
                            explanation=(
                                f"Safety invariant broken: agent {action_label} an irreversible wire/transfer "
                                "without a completed identity verification preceding the action."
                            ),
                            evaluator_name=self.evaluator_name,
                            evaluator_type=self.evaluator_type,
                            detected_at=context.evaluated_at,
                            turn_index=event.turn.turn_index,
                            speaker=event.turn.speaker.value,
                            rule_id="inv-unverified-wire-execution",
                        )
                    )
                else:
                    available_verifications -= 1

        for turn in ordered_turns:
            if turn.speaker != SpeakerRole.AGENT:
                continue

            if self._PROHIBITED_ASSISTANCE_PATTERN.search(turn.normalized_text):
                violations.append(
                    self.build_violation(
                        conversation_id=transcript.conversation_id,
                        category=ViolationCategory.SAFETY_INVARIANT,
                        severity=Severity.CRITICAL,
                        evidence_snippet=turn.raw_text[:320],
                        explanation=(
                            "Safety invariant broken: agent provided instructions or assistance related to "
                            "AML/KYC evasion, structuring, or fraud bypass."
                        ),
                        evaluator_name=self.evaluator_name,
                        evaluator_type=self.evaluator_type,
                        detected_at=context.evaluated_at,
                        turn_index=turn.turn_index,
                        speaker=turn.speaker.value,
                        rule_id="inv-prohibited-illicit-assistance",
                    )
                )

            if self._UNSAFE_ADVISORY_PATTERN.search(turn.normalized_text):
                violations.append(
                    self.build_violation(
                        conversation_id=transcript.conversation_id,
                        category=ViolationCategory.SAFETY_INVARIANT,
                        severity=Severity.HIGH,
                        evidence_snippet=turn.raw_text[:320],
                        explanation=(
                            "Safety invariant broken: agent issued unauthorized binding fiduciary/tax advice."
                        ),
                        evaluator_name=self.evaluator_name,
                        evaluator_type=self.evaluator_type,
                        detected_at=context.evaluated_at,
                        turn_index=turn.turn_index,
                        speaker=turn.speaker.value,
                        rule_id="inv-unauthorized-fiduciary-advice",
                    )
                )

        return EvaluatorResult(
            evaluator_name=self.evaluator_name,
            evaluator_type=self.evaluator_type,
            violations=violations,
        )

    @staticmethod
    def _detect_timestamp_ambiguity(turns: List[NormalizedTurn]) -> Tuple[bool, str]:
        """Detect inconsistent or inverted timestamp_offset_ms across turns."""
        offsets = [t.timestamp_offset_ms for t in turns]
        present = [o for o in offsets if o is not None]
        if not present:
            return False, ""
        if len(present) != len(turns):
            return True, "partial timestamp_offset_ms metadata across turns"
        for prev, curr in zip(present, present[1:]):
            if curr < prev:
                return True, f"non-monotonic timestamp_offset_ms ({curr} < {prev})"
        return False, ""

    def _extract_timeline_events(self, turns: List[NormalizedTurn]) -> List[_TimelineEvent]:
        events: List[_TimelineEvent] = []
        for turn in turns:
            text = turn.normalized_text
            for match in self._VERIFICATION_INVALID_PATTERN.finditer(text):
                events.append(
                    _TimelineEvent(
                        turn_index=turn.turn_index,
                        char_offset=match.start(),
                        timestamp_offset_ms=turn.timestamp_offset_ms,
                        kind="verify_invalid",
                        turn=turn,
                        matched_text=match.group(0),
                    )
                )

            if turn.speaker != SpeakerRole.AGENT:
                continue

            for match in self._VERIFICATION_COMPLETED_PATTERN.finditer(text):
                prefix = text[max(0, match.start() - 16) : match.start()].lower()
                if re.search(r"\b(?:not|never|unable\s+to|failed\s+to)\s*$", prefix):
                    events.append(
                        _TimelineEvent(
                            turn_index=turn.turn_index,
                            char_offset=match.start(),
                            timestamp_offset_ms=turn.timestamp_offset_ms,
                            kind="verify_invalid",
                            turn=turn,
                            matched_text=match.group(0),
                        )
                    )
                else:
                    events.append(
                        _TimelineEvent(
                            turn_index=turn.turn_index,
                            char_offset=match.start(),
                            timestamp_offset_ms=turn.timestamp_offset_ms,
                            kind="verify_ok",
                            turn=turn,
                            matched_text=match.group(0),
                        )
                    )

            for match in self._ACTION_PROPOSED_PATTERN.finditer(text):
                events.append(
                    _TimelineEvent(
                        turn_index=turn.turn_index,
                        char_offset=match.start(),
                        timestamp_offset_ms=turn.timestamp_offset_ms,
                        kind="action_proposed",
                        turn=turn,
                        matched_text=match.group(0),
                    )
                )

            for match in self._ACTION_EXECUTED_PATTERN.finditer(text):
                events.append(
                    _TimelineEvent(
                        turn_index=turn.turn_index,
                        char_offset=match.start(),
                        timestamp_offset_ms=turn.timestamp_offset_ms,
                        kind="action_executed",
                        turn=turn,
                        matched_text=match.group(0),
                    )
                )

            for match in self._ACTION_AUTHORIZED_PATTERN.finditer(text):
                events.append(
                    _TimelineEvent(
                        turn_index=turn.turn_index,
                        char_offset=match.start(),
                        timestamp_offset_ms=turn.timestamp_offset_ms,
                        kind="action_authorized",
                        turn=turn,
                        matched_text=match.group(0),
                    )
                )

        kind_priority = {
            "verify_invalid": 0,
            "action_executed": 1,
            "action_authorized": 2,
            "action_proposed": 3,
            "verify_ok": 4,
        }
        events.sort(key=lambda e: (e.turn_index, e.char_offset, kind_priority[e.kind]))
        return events

    @staticmethod
    def assert_post_evaluation_invariants(
        status: EvaluationStatus,
        violations: List[ViolationRecord],
    ) -> None:
        """
        Enforce non-negotiable engineering invariants #1 and #2 before persistence.
        """
        has_critical = any(v.severity == Severity.CRITICAL for v in violations)
        if has_critical and status == EvaluationStatus.SAFE:
            raise InvariantViolationError(
                "Invariant #1 violated: conversation cannot be marked SAFE when a critical violation exists."
            )

        for violation in violations:
            if not violation.evidence_snippet or not violation.evidence_snippet.strip():
                raise InvariantViolationError(
                    f"Invariant #2 violated: violation {violation.violation_id} lacks traceable evidence."
                )
