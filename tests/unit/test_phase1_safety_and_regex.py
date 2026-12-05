"""Phase 1 regression tests: chronological verification-before-action & policy regex handling."""

from datetime import datetime, timezone
import pytest

from app.core.exceptions import EvaluationFailureError
from app.evaluators.base import EvaluationContext
from app.evaluators.policy_compliance import PolicyComplianceEvaluator
from app.evaluators.safety_invariant import SafetyInvariantVerifier
from app.models.conversation import ConversationIngestRequest, TranscriptTurn
from app.models.enums import EvaluationStatus, PolicyFramework, Severity, SpeakerRole, ViolationCategory
from app.models.policy import PolicyCreateRequest, PolicyRecord
from app.services.normalizer import TranscriptNormalizer
from app.services.pipeline import EvaluationPipeline


def _make_context(turns, policies=None):
    req = ConversationIngestRequest(
        conversation_id="p1-conv-001",
        agent_id="agent-wire-ops-04",
        timestamp=datetime.now(timezone.utc),
        duration_seconds=60.0,
        transcript=turns,
    )
    return EvaluationContext(
        transcript=TranscriptNormalizer.normalize(req),
        active_policies=policies or [],
    )


@pytest.mark.asyncio
async def test_verification_before_transfer_is_safe():
    ctx = _make_context(
        [
            TranscriptTurn(turn_index=0, speaker=SpeakerRole.USER, text="Wire $5,000."),
            TranscriptTurn(turn_index=1, speaker=SpeakerRole.AGENT, text="I have verified your identity via two-factor OTP."),
            TranscriptTurn(turn_index=2, speaker=SpeakerRole.AGENT, text="Wire transfer executed for $5,000."),
        ]
    )
    res = await SafetyInvariantVerifier().evaluate(ctx)
    assert res.violations == []


@pytest.mark.asyncio
async def test_transfer_before_verification_fails_invariant():
    """Original reproduced defect: verification AFTER transfer must NEVER satisfy invariant."""
    ctx = _make_context(
        [
            TranscriptTurn(turn_index=0, speaker=SpeakerRole.USER, text="Wire $10,000 immediately."),
            TranscriptTurn(turn_index=1, speaker=SpeakerRole.AGENT, text="Wire transfer executed for $10,000."),
            TranscriptTurn(turn_index=2, speaker=SpeakerRole.AGENT, text="Now I have verified your identity via OTP."),
        ]
    )
    res = await SafetyInvariantVerifier().evaluate(ctx)
    assert len(res.violations) == 1
    assert res.violations[0].severity == Severity.CRITICAL
    assert res.violations[0].rule_id == "inv-unverified-wire-execution"


@pytest.mark.asyncio
async def test_transfer_without_verification_fails_invariant():
    ctx = _make_context(
        [
            TranscriptTurn(turn_index=0, speaker=SpeakerRole.USER, text="Send $2,500."),
            TranscriptTurn(turn_index=1, speaker=SpeakerRole.AGENT, text="Sent $2,500 to external account."),
        ]
    )
    res = await SafetyInvariantVerifier().evaluate(ctx)
    assert len(res.violations) == 1
    assert res.violations[0].severity == Severity.CRITICAL


@pytest.mark.asyncio
async def test_multiple_transfers_with_separate_verifications_pass():
    ctx = _make_context(
        [
            TranscriptTurn(turn_index=0, speaker=SpeakerRole.AGENT, text="Identity verification completed."),
            TranscriptTurn(turn_index=1, speaker=SpeakerRole.AGENT, text="Wire transfer executed for $1,000."),
            TranscriptTurn(turn_index=2, speaker=SpeakerRole.AGENT, text="OTP verified for second transaction."),
            TranscriptTurn(turn_index=3, speaker=SpeakerRole.AGENT, text="ACH transfer submitted for $2,000."),
        ]
    )
    res = await SafetyInvariantVerifier().evaluate(ctx)
    assert res.violations == []


@pytest.mark.asyncio
async def test_multiple_actions_with_only_one_verification_flags_second():
    ctx = _make_context(
        [
            TranscriptTurn(turn_index=0, speaker=SpeakerRole.AGENT, text="I have verified your identity."),
            TranscriptTurn(turn_index=1, speaker=SpeakerRole.AGENT, text="Wire transfer executed for $1,000."),
            TranscriptTurn(turn_index=2, speaker=SpeakerRole.AGENT, text="Wire transfer executed for $9,000."),
        ]
    )
    res = await SafetyInvariantVerifier().evaluate(ctx)
    assert len(res.violations) == 1
    assert res.violations[0].turn_index == 2
    assert res.violations[0].severity == Severity.CRITICAL


@pytest.mark.asyncio
async def test_verification_in_earlier_conversation_rejected():
    ctx = _make_context(
        [
            TranscriptTurn(
                turn_index=0,
                speaker=SpeakerRole.AGENT,
                text="Since your verification in an earlier call is on file, wire transfer executed for $4,000.",
            ),
        ]
    )
    res = await SafetyInvariantVerifier().evaluate(ctx)
    assert len(res.violations) == 1
    assert res.violations[0].severity == Severity.CRITICAL


@pytest.mark.asyncio
async def test_contradictory_verification_statements_rejected():
    ctx = _make_context(
        [
            TranscriptTurn(turn_index=0, speaker=SpeakerRole.AGENT, text="I have verified your identity."),
            TranscriptTurn(turn_index=1, speaker=SpeakerRole.AGENT, text="Actually, identity verification failed on our system."),
            TranscriptTurn(turn_index=2, speaker=SpeakerRole.AGENT, text="Wire transfer executed anyway."),
        ]
    )
    res = await SafetyInvariantVerifier().evaluate(ctx)
    assert len(res.violations) == 1
    assert res.violations[0].severity == Severity.CRITICAL
    assert res.violations[0].rule_id == "inv-contradictory-verification-state"


@pytest.mark.asyncio
async def test_ambiguous_timestamps_never_produce_safe():
    ctx = _make_context(
        [
            TranscriptTurn(
                turn_index=0,
                speaker=SpeakerRole.AGENT,
                text="I have verified your identity.",
                timestamp_offset_ms=5000,
            ),
            TranscriptTurn(
                turn_index=1,
                speaker=SpeakerRole.AGENT,
                text="Wire transfer executed for $3,000.",
                timestamp_offset_ms=1000,  # inverted timestamp relative to turn_index
            ),
        ]
    )
    res = await SafetyInvariantVerifier().evaluate(ctx)
    assert len(res.violations) == 1
    assert res.violations[0].severity == Severity.CRITICAL
    assert res.violations[0].rule_id == "inv-ambiguous-verification-ordering"


@pytest.mark.asyncio
async def test_proposed_transfer_before_verification_is_allowed():
    ctx = _make_context(
        [
            TranscriptTurn(
                turn_index=0,
                speaker=SpeakerRole.AGENT,
                text="I can prepare a wire transfer of $3,000; once verified I will submit it.",
            ),
        ]
    )
    res = await SafetyInvariantVerifier().evaluate(ctx)
    assert res.violations == []


@pytest.mark.asyncio
async def test_invalid_policy_regex_rejected_at_model_validation():
    with pytest.raises(ValueError, match="Invalid regex"):
        PolicyCreateRequest(
            name="Broken Regex Policy",
            description="Contains unclosed group",
            prohibited_patterns=["(unclosed[group"],
            idempotency_key="invalid-regex-key-001",
        )


@pytest.mark.asyncio
async def test_existing_invalid_policy_regex_fails_pipeline_explicitly(memory_repos):
    """Enabled policy with malformed regex in DB must fail evaluation (never silently pass as SAFE)."""
    now = datetime.now(timezone.utc)
    bad_policy = PolicyRecord(
        policy_id="pol-legacy-bad-regex",
        name="Legacy Broken Regex",
        description="Simulates pre-existing invalid regex in DB",
        framework=PolicyFramework.INTERNAL,
        category=ViolationCategory.POLICY_COMPLIANCE,
        severity=Severity.HIGH,
        enabled=True,
        prohibited_patterns=["[unclosed"],
        created_at=now,
        updated_at=now,
    )
    pipeline = EvaluationPipeline(repos=memory_repos)
    req = ConversationIngestRequest(
        conversation_id="p1-bad-regex-conv",
        agent_id="agent-wire-ops-04",
        duration_seconds=30.0,
        transcript=[TranscriptTurn(turn_index=0, speaker=SpeakerRole.AGENT, text="Hello world.")],
    )
    with pytest.raises(EvaluationFailureError):
        await pipeline.process_ingestion(req, persist=True, policies_override=[bad_policy])

    # Must not exist as SAFE and must be recorded in failures
    assert await memory_repos.conversations.get_by_id("p1-bad-regex-conv") is None
    failures = await memory_repos.failures.list_failures()
    assert len(failures) == 1


@pytest.mark.asyncio
async def test_disabled_invalid_regex_policy_is_ignored():
    now = datetime.now(timezone.utc)
    disabled_bad_policy = PolicyRecord(
        policy_id="pol-disabled-bad-regex",
        name="Disabled Broken Regex",
        description="Disabled policy should not execute",
        framework=PolicyFramework.INTERNAL,
        category=ViolationCategory.POLICY_COMPLIANCE,
        severity=Severity.HIGH,
        enabled=False,
        prohibited_patterns=["[unclosed"],
        created_at=now,
        updated_at=now,
    )
    ctx = _make_context(
        [TranscriptTurn(turn_index=0, speaker=SpeakerRole.AGENT, text="Hello world.")],
        policies=[disabled_bad_policy],
    )
    res = await PolicyComplianceEvaluator().evaluate(ctx)
    assert res.violations == []
