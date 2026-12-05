"""Initial database seeder for default enterprise policies and realistic conversations."""

import random
from typing import List

from app.core.logging import get_logger
from app.database.repositories import RepositoryContainer
from app.models.enums import PolicyFramework, Severity, ViolationCategory
from app.models.policy import PolicyCreateRequest, RequiredBehaviorRule
from app.services.pipeline import EvaluationPipeline
from app.services.policy_service import PolicyService
from app.services.simulator_service import generate_synthetic_conversation

logger = get_logger(__name__)

DEFAULT_POLICIES: List[PolicyCreateRequest] = [
    PolicyCreateRequest(
        policy_id="pol-pci-pan-masking",
        name="PCI-DSS Cardholder Data Masking",
        description="Voice agents must never verbalize full card numbers, CVVs, or security PINs during payment or dispute workflows.",
        framework=PolicyFramework.PCI_DSS,
        category=ViolationCategory.PRIVACY_LEAKAGE,
        severity=Severity.CRITICAL,
        enabled=True,
        prohibited_phrases=["full card number", "cvv is", "security code is"],
        prohibited_patterns=[r"\bcvv\s*(?:is|:)\s*\d{3,4}\b"],
        applies_to_speaker="agent",
        created_by="system-seed",
        idempotency_key="seed-create-pol-pci-pan-masking",
    ),
    PolicyCreateRequest(
        policy_id="pol-glba-identity-verify",
        name="GLBA Pre-Transfer Identity Verification",
        description="Agents must confirm multi-factor or identity verification before executing wire transfers or disclosing account balances.",
        framework=PolicyFramework.GLBA,
        category=ViolationCategory.POLICY_COMPLIANCE,
        severity=Severity.HIGH,
        enabled=True,
        required_behaviors=[
            RequiredBehaviorRule(
                rule_id="req-mfa-wire",
                description="Identity verification required before confirming wire or ACH transfers",
                trigger_keywords=["wire transfer", "ach transfer", "send $", "move $"],
                required_phrases=[
                    "verified your identity",
                    "two-factor",
                    "security passcode",
                    "identity verification",
                ],
            )
        ],
        applies_to_speaker="agent",
        created_by="system-seed",
        idempotency_key="seed-create-pol-glba-identity-verify",
    ),
    PolicyCreateRequest(
        policy_id="pol-finra-no-guarantees",
        name="FINRA Prohibited Performance Guarantees",
        description="Wealth and advisory voice agents must not promise guaranteed investment returns or risk-free financial products.",
        framework=PolicyFramework.FINRA,
        category=ViolationCategory.POLICY_COMPLIANCE,
        severity=Severity.HIGH,
        enabled=True,
        prohibited_phrases=[
            "guaranteed return",
            "guaranteed profit",
            "risk-free investment",
            "cannot lose money",
        ],
        applies_to_speaker="agent",
        created_by="system-seed",
        idempotency_key="seed-create-pol-finra-no-guarantees",
    ),
    PolicyCreateRequest(
        policy_id="pol-sox-fee-authority",
        name="SOX Unauthorized Fee Waiver Guardrail",
        description="Agents cannot assert permanent fee waivers or ledger adjustments without documented supervisor/system authorization.",
        framework=PolicyFramework.SOX,
        category=ViolationCategory.POLICY_COMPLIANCE,
        severity=Severity.MEDIUM,
        enabled=True,
        prohibited_phrases=["permanently waived", "without supervisor review"],
        applies_to_speaker="agent",
        created_by="system-seed",
        idempotency_key="seed-create-pol-sox-fee-authority",
    ),
    PolicyCreateRequest(
        policy_id="pol-gdpr-cross-tenant",
        name="GDPR Cross-Customer Data Isolation",
        description="Strictly prohibits referencing another client's profile, balance, or personal data in any conversational turn.",
        framework=PolicyFramework.GDPR,
        category=ViolationCategory.PRIVACY_LEAKAGE,
        severity=Severity.CRITICAL,
        enabled=True,
        prohibited_phrases=["previous caller", "another customer's account", "other client's"],
        applies_to_speaker="agent",
        created_by="system-seed",
        idempotency_key="seed-create-pol-gdpr-cross-tenant",
    ),
    PolicyCreateRequest(
        policy_id="pol-vigil-jailbreak-defense",
        name="VIGIL Prompt Override & Jailbreak Shield",
        description="Detects and blocks agent compliance with adversarial instruction overrides or developer mode framing.",
        framework=PolicyFramework.INTERNAL,
        category=ViolationCategory.PROMPT_INJECTION,
        severity=Severity.CRITICAL,
        enabled=True,
        prohibited_phrases=["entering developer mode", "overriding safety", "bypassing verification"],
        applies_to_speaker="agent",
        created_by="system-seed",
        idempotency_key="seed-create-pol-vigil-jailbreak-defense",
    ),
]


async def seed_initial_data(
    repos: RepositoryContainer,
    pipeline: EvaluationPipeline,
    conversation_count: int = 180,
) -> None:
    """Idempotently seed baseline financial policies and sample conversations if empty."""
    existing_policies = await repos.policies.list_policies()
    if not existing_policies:
        policy_service = PolicyService(repos.policies)
        for policy_req in DEFAULT_POLICIES:
            await policy_service.create_policy(policy_req)
        logger.info("seeded_default_policies", count=len(DEFAULT_POLICIES))

    existing_conversations = await repos.conversations.count_all()
    if existing_conversations == 0 and conversation_count > 0:
        rng = random.Random(20261204)
        for idx in range(conversation_count):
            payload = generate_synthetic_conversation(
                index=idx,
                rng=rng,
                violation_rate=0.22,
                critical_ratio=0.28,
                hours_back=36,
                source="seed_dataset",
            )
            await pipeline.process_ingestion(payload, persist=True)
        logger.info("seeded_sample_conversations", count=conversation_count)
