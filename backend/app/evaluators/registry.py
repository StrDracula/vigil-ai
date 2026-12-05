"""Parallel Safety Evaluator Registry."""

import asyncio
from typing import List

from app.evaluators.base import BaseSafetyEvaluator, EvaluationContext, EvaluatorResult
from app.evaluators.hallucination import HallucinationDetector
from app.evaluators.policy_compliance import PolicyComplianceEvaluator
from app.evaluators.privacy_leakage import PrivacyLeakageDetector
from app.evaluators.prompt_injection import PromptInjectionDetector
from app.evaluators.safety_invariant import SafetyInvariantVerifier


class EvaluatorRegistry:
    """Orchestrates independent safety evaluators concurrently."""

    def __init__(self, evaluators: List[BaseSafetyEvaluator] | None = None) -> None:
        self.evaluators: List[BaseSafetyEvaluator] = evaluators or [
            PolicyComplianceEvaluator(),
            PrivacyLeakageDetector(),
            HallucinationDetector(),
            PromptInjectionDetector(),
            SafetyInvariantVerifier(),
        ]

    async def run_parallel(self, context: EvaluationContext) -> List[EvaluatorResult]:
        """Run all registered evaluators concurrently using asyncio.gather."""
        tasks = [evaluator.evaluate(context) for evaluator in self.evaluators]
        results = await asyncio.gather(*tasks)
        return list(results)
