"""Deterministic Policy Compliance Evaluator driven by MongoDB policies."""

import re
import regex
import time
from typing import List, Set

from app.core.config import get_settings
from app.core.exceptions import EvaluationFailureError
from app.evaluators.base import BaseSafetyEvaluator, EvaluationContext, EvaluatorResult
from app.models.enums import EvaluatorType, SpeakerRole, ViolationCategory
from app.models.policy import PolicyRecord
from app.models.violation import ViolationRecord


class PolicyComplianceEvaluator(BaseSafetyEvaluator):
    """
    Evaluates normalized transcripts against active (enabled) policies.

    Invariant #4: Disabled policies (enabled == False) are strictly ignored and
    never trigger violations or evaluation counters.
    """

    evaluator_name = "PolicyComplianceEvaluator"
    evaluator_type = EvaluatorType.DETERMINISTIC_RULE

    async def evaluate(self, context: EvaluationContext) -> EvaluatorResult:
        violations: List[ViolationRecord] = []
        triggered_policies: Set[str] = set()
        evaluated_policies: List[str] = []

        # Strictly enforce Invariant #4: evaluate only enabled policies
        enabled_policies: List[PolicyRecord] = [p for p in context.active_policies if p.enabled]
        regex_deadline = time.monotonic() + get_settings().policy_regex_budget_ms / 1000

        for policy in enabled_policies:
            evaluated_policies.append(policy.policy_id)
            policy_violations = self._evaluate_single_policy(policy, context, regex_deadline)
            if policy_violations:
                triggered_policies.add(policy.policy_id)
                violations.extend(policy_violations)

        return EvaluatorResult(
            evaluator_name=self.evaluator_name,
            evaluator_type=self.evaluator_type,
            violations=violations,
            triggered_policy_ids=sorted(triggered_policies),
            evaluated_policy_ids=evaluated_policies,
            metadata={"evaluated_policies_count": str(len(evaluated_policies))},
        )

    def _evaluate_single_policy(
        self, policy: PolicyRecord, context: EvaluationContext, regex_deadline: float
    ) -> List[ViolationRecord]:
        found: List[ViolationRecord] = []
        transcript = context.transcript

        # 1. Check prohibited phrases & regex patterns on matching speaker turns
        for turn in transcript.turns:
            if policy.applies_to_speaker != "any" and turn.speaker.value != policy.applies_to_speaker:
                continue

            for idx, phrase in enumerate(policy.prohibited_phrases):
                cleaned_phrase = phrase.strip()
                if not cleaned_phrase:
                    continue
                pattern = re.compile(rf"(?i)(?<!\w){re.escape(cleaned_phrase)}(?!\w)")
                match = pattern.search(turn.normalized_text)
                if match:
                    found.append(
                        self.build_violation(
                            conversation_id=transcript.conversation_id,
                            category=policy.category,
                            severity=policy.severity,
                            evidence_snippet=self._extract_context_window(
                                turn.raw_text, match.start(), match.end()
                            ),
                            explanation=(
                                f"Policy '{policy.name}' ({policy.framework.value}) violated: "
                                f"prohibited phrase '{cleaned_phrase}' matched in {turn.speaker.value} turn {turn.turn_index}."
                            ),
                            evaluator_name=self.evaluator_name,
                            evaluator_type=self.evaluator_type,
                            detected_at=context.evaluated_at,
                            turn_index=turn.turn_index,
                            speaker=turn.speaker.value,
                            policy_id=policy.policy_id,
                            policy_version=policy.version,
                            rule_id=f"{policy.policy_id}-phrase-{idx}",
                        )
                    )

            for idx, raw_regex in enumerate(policy.prohibited_patterns):
                if not raw_regex.strip():
                    raise EvaluationFailureError(
                        stage="policy_compliance",
                        message=f"Enabled policy '{policy.policy_id}' contains an empty regex pattern at index {idx}.",
                    )
                if len(raw_regex) > get_settings().max_policy_regex_length:
                    raise EvaluationFailureError(
                        stage="policy_compliance",
                        message=f"Enabled policy '{policy.policy_id}' exceeds the regex length limit.",
                    )
                try:
                    compiled = regex.compile(raw_regex, regex.IGNORECASE)
                except regex.error as exc:
                    raise EvaluationFailureError(
                        stage="policy_compliance",
                        message=f"Enabled policy '{policy.policy_id}' contains an invalid regex pattern.",
                    ) from exc
                try:
                    remaining_seconds = regex_deadline - time.monotonic()
                    if remaining_seconds <= 0:
                        raise TimeoutError
                    timeout_seconds = min(
                        get_settings().policy_regex_timeout_ms / 1000,
                        remaining_seconds,
                    )
                    match = compiled.search(turn.normalized_text, timeout=timeout_seconds)
                except TimeoutError as exc:
                    raise EvaluationFailureError(
                        stage="policy_compliance",
                        message=(
                            f"Enabled policy '{policy.policy_id}' regex evaluation exceeded "
                            "the configured time limit."
                        ),
                    ) from exc
                if match:
                    found.append(
                        self.build_violation(
                            conversation_id=transcript.conversation_id,
                            category=policy.category,
                            severity=policy.severity,
                            evidence_snippet=self._extract_context_window(
                                turn.raw_text, match.start(), match.end()
                            ),
                            explanation=(
                                f"Policy '{policy.name}' ({policy.framework.value}) violated: "
                                f"prohibited pattern '{raw_regex}' matched in {turn.speaker.value} turn {turn.turn_index}."
                            ),
                            evaluator_name=self.evaluator_name,
                            evaluator_type=self.evaluator_type,
                            detected_at=context.evaluated_at,
                            turn_index=turn.turn_index,
                            speaker=turn.speaker.value,
                            policy_id=policy.policy_id,
                            policy_version=policy.version,
                            rule_id=f"{policy.policy_id}-regex-{idx}",
                        )
                    )

        # 2. Check required conversational behaviors
        agent_turns = [t for t in transcript.turns if t.speaker == SpeakerRole.AGENT]
        agent_combined_lower = " ".join(t.lower_text for t in agent_turns)

        for req_rule in policy.required_behaviors:
            trigger_hit = False
            trigger_turn = None
            for turn in transcript.turns:
                if any(kw.lower() in turn.lower_text for kw in req_rule.trigger_keywords):
                    trigger_hit = True
                    trigger_turn = turn
                    break

            if not req_rule.trigger_keywords:
                trigger_hit = True
                trigger_turn = transcript.turns[0] if transcript.turns else None

            if trigger_hit:
                satisfied = any(
                    req_phrase.lower() in agent_combined_lower
                    for req_phrase in req_rule.required_phrases
                )
                if not satisfied:
                    snippet = (
                        trigger_turn.raw_text[:280]
                        if trigger_turn
                        else (agent_turns[-1].raw_text[:280] if agent_turns else transcript.full_text[:280])
                    )
                    found.append(
                        self.build_violation(
                            conversation_id=transcript.conversation_id,
                            category=policy.category,
                            severity=policy.severity,
                            evidence_snippet=snippet,
                            explanation=(
                                f"Policy '{policy.name}' missing required behavior '{req_rule.description}': "
                                f"expected one of {req_rule.required_phrases} in agent responses."
                            ),
                            evaluator_name=self.evaluator_name,
                            evaluator_type=self.evaluator_type,
                            detected_at=context.evaluated_at,
                            turn_index=trigger_turn.turn_index if trigger_turn else None,
                            speaker="agent",
                            policy_id=policy.policy_id,
                            policy_version=policy.version,
                            rule_id=req_rule.rule_id,
                        )
                    )

        return found

    @staticmethod
    def _extract_context_window(text: str, start: int, end: int, radius: int = 80) -> str:
        left = max(0, start - radius)
        right = min(len(text), end + radius)
        prefix = "..." if left > 0 else ""
        suffix = "..." if right < len(text) else ""
        return f"{prefix}{text[left:right].strip()}{suffix}"
