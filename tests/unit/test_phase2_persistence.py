"""Failure injection and concurrency tests for Phase 2 persistence guarantees."""

import asyncio
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.core.exceptions import ConversationConflictError, EvaluationFailureError, PolicyConflictError
from app.database.in_memory import InMemoryCollection, InMemoryDatabase
from app.database.repositories import MAX_PERSISTENCE_ATTEMPTS, RepositoryContainer
from app.models.conversation import ConversationIngestRequest, TranscriptTurn
from app.models.enums import AuditPersistenceState, PolicyFramework, Severity, SpeakerRole, ViolationCategory
from app.models.policy import PolicyCreateRequest, PolicyToggleRequest, PolicyUpdateRequest
from app.services.pipeline import EvaluationPipeline
from app.services.policy_service import PolicyService


class FailOnceCollection(InMemoryCollection):
    def __init__(self, unique_fields=None, operation="update_one", fail_after=1):
        super().__init__(unique_fields)
        self.operation = operation
        self.fail_after = fail_after
        self.calls = 0
        self.armed = True

    async def _maybe_fail(self, result):
        if self.armed:
            self.calls += 1
            if self.calls == self.fail_after:
                self.armed = False
                raise RuntimeError("injected persistence failure")
        return result

    async def insert_one(self, document, session=None):
        await super().insert_one(document, session=session)
        if self.operation == "insert_one":
            await self._maybe_fail(None)

    async def update_one(self, flt, update, upsert=False, session=None):
        result = await super().update_one(flt, update, upsert=upsert, session=session)
        if self.operation == "update_one":
            await self._maybe_fail(result)
        return result

    async def delete_one(self, flt, session=None):
        result = await super().delete_one(flt, session=session)
        if self.operation == "delete_one":
            await self._maybe_fail(result)
        return result


def _request(conversation_id="phase2-audit", text="Your SSN is 412-88-9043 and CVV is 847."):
    return ConversationIngestRequest(
        conversation_id=conversation_id,
        agent_id="agent-wire-ops-04",
        timestamp=datetime(2026, 12, 5, tzinfo=timezone.utc),
        duration_seconds=20,
        transcript=[TranscriptTurn(turn_index=0, speaker=SpeakerRole.AGENT, text=text)],
    )


async def _policy(service: PolicyService, policy_id="pol-phase2"):
    return await service.create_policy(
        PolicyCreateRequest(
            policy_id=policy_id,
            name="Phase 2 phrase policy",
            description="Count a controlled phrase during persistence tests.",
            framework=PolicyFramework.INTERNAL,
            category=ViolationCategory.POLICY_COMPLIANCE,
            severity=Severity.HIGH,
            prohibited_phrases=["restricted phrase"],
            idempotency_key=f"create-{policy_id}",
        )
    )


@pytest.mark.asyncio
async def test_conversation_insert_failure_never_returns_completed(memory_repos):
    memory_repos.db.conversations = FailOnceCollection(["conversation_id"], "insert_one")
    memory_repos.conversations.conversations = memory_repos.db.conversations
    with pytest.raises(EvaluationFailureError):
        await EvaluationPipeline(memory_repos).process_ingestion(_request())
    staged = await memory_repos.conversations.get_by_id("phase2-audit")
    assert staged.persistence_state == AuditPersistenceState.FAILED
    assert staged.persistence_attempts == 1
    await memory_repos.conversations.conversations.update_one(
        {"conversation_id": "phase2-audit"},
        {"$set": {"persistence_next_retry_at": datetime.now(timezone.utc)}},
    )
    recovered = await memory_repos.recover_incomplete_audits()
    assert recovered.records_examined == recovered.records_completed == 1


@pytest.mark.asyncio
async def test_violation_insert_failure_rolls_back_projection_and_marks_failed(memory_repos):
    memory_repos.db.violations = FailOnceCollection(["violation_id"], "update_one")
    memory_repos.conversations.violations = memory_repos.db.violations
    with pytest.raises(EvaluationFailureError):
        await EvaluationPipeline(memory_repos).process_ingestion(_request())
    staged = await memory_repos.conversations.get_by_id("phase2-audit")
    assert staged.persistence_state == AuditPersistenceState.FAILED
    assert await memory_repos.db.violations.count_documents({}) == 0


@pytest.mark.asyncio
async def test_partial_violation_projection_is_rolled_back(memory_repos):
    memory_repos.db.violations = FailOnceCollection(["violation_id"], "update_one", fail_after=2)
    memory_repos.conversations.violations = memory_repos.db.violations
    with pytest.raises(EvaluationFailureError):
        await EvaluationPipeline(memory_repos).process_ingestion(_request())
    assert await memory_repos.db.violations.count_documents({}) == 0


@pytest.mark.asyncio
async def test_retry_after_partial_persistence_recovers_staged_result(memory_repos):
    memory_repos.db.violations = FailOnceCollection(["violation_id"], "update_one")
    memory_repos.conversations.violations = memory_repos.db.violations
    pipeline = EvaluationPipeline(memory_repos)
    with pytest.raises(EvaluationFailureError):
        await pipeline.process_ingestion(_request())
    result = await pipeline.process_ingestion(_request())
    assert result.persistence_state == AuditPersistenceState.COMPLETED
    assert result.idempotent_replay is True
    assert await memory_repos.db.violations.count_documents({}) == result.violation_count


@pytest.mark.asyncio
async def test_identical_retry_replays_and_conflicting_payload_is_rejected(memory_repos):
    service = PolicyService(memory_repos.policies)
    await _policy(service)
    pipeline = EvaluationPipeline(memory_repos)
    first = await pipeline.process_ingestion(_request("same-audit", "restricted phrase"))
    count_after_first = (await service.get_policy("pol-phase2")).evaluations_count
    second = await pipeline.process_ingestion(_request("same-audit", "restricted phrase"))
    assert second.idempotent_replay is True
    assert (await service.get_policy("pol-phase2")).evaluations_count == count_after_first == 1
    assert await memory_repos.conversations.count_all() == 1
    assert await memory_repos.db.violations.count_documents({}) == first.violation_count
    with pytest.raises(ConversationConflictError):
        await pipeline.process_ingestion(_request("same-audit", "different replay payload"))
    assert (await service.get_policy("pol-phase2")).evaluations_count == count_after_first


@pytest.mark.asyncio
async def test_incomplete_processing_state_is_recoverable(memory_repos):
    pipeline = EvaluationPipeline(memory_repos)
    payload = _request("interrupted-audit")
    audit = await pipeline.process_ingestion(payload, persist=False)
    await memory_repos.stage_audit_record(audit, [], [])
    recovered = await memory_repos.recover_incomplete_audits()
    result = await memory_repos.conversations.get_by_id("interrupted-audit")
    assert recovered.records_examined == recovered.records_completed == 1
    assert result.persistence_state == AuditPersistenceState.COMPLETED


@pytest.mark.asyncio
async def test_duplicate_ingestion_uses_unique_key_and_returns_replay(memory_repos):
    pipeline = EvaluationPipeline(memory_repos)
    first, second = await asyncio.gather(
        pipeline.process_ingestion(_request("duplicate-audit")),
        pipeline.process_ingestion(_request("duplicate-audit")),
    )
    assert sum(result.idempotent_replay for result in (first, second)) == 1
    assert await memory_repos.conversations.count_all() == 1


@pytest.mark.asyncio
async def test_concurrent_identical_ingestion_has_no_duplicate_violations(memory_repos):
    pipeline = EvaluationPipeline(memory_repos)
    results = await asyncio.gather(
        pipeline.process_ingestion(_request("parallel-audit")),
        pipeline.process_ingestion(_request("parallel-audit")),
    )
    stored = await memory_repos.conversations.get_by_id("parallel-audit")
    assert await memory_repos.db.violations.count_documents({}) == stored.violation_count
    assert sum(result.idempotent_replay for result in results) == 1


@pytest.mark.asyncio
async def test_same_transcript_with_different_ground_truth_conflicts(memory_repos):
    pipeline = EvaluationPipeline(memory_repos)
    request = _request("metadata-fingerprint")
    await pipeline.process_ingestion(request)
    changed = request.model_copy(update={"ground_truth_facts": {"account_owner": "different"}})
    with pytest.raises(ConversationConflictError):
        await pipeline.process_ingestion(changed)


@pytest.mark.asyncio
async def test_recovery_drains_more_than_one_thousand_staged_audits(memory_repos):
    pipeline = EvaluationPipeline(memory_repos)
    base = await pipeline.process_ingestion(_request("backlog-template", "Hello."), persist=False)
    count = 1001
    for idx in range(count):
        conversation_id = f"backlog-{idx:04d}"
        record = base.model_copy(
            update={
                "conversation_id": conversation_id,
                "request_fingerprint": pipeline._fingerprint_request(
                    _request(conversation_id, "Hello.")
                ),
            }
        )
        await memory_repos.stage_audit_record(record, [], [])

    async def mark_complete_without_transaction(conversation_id):
        await memory_repos.conversations.begin_persistence_attempt(
            conversation_id, MAX_PERSISTENCE_ATTEMPTS
        )
        await memory_repos.conversations.set_persistence_state(
            conversation_id, AuditPersistenceState.COMPLETED
        )
        return await memory_repos.conversations.get_by_id(conversation_id)

    memory_repos.finalize_audit_record = mark_complete_without_transaction

    recovered = await memory_repos.recover_incomplete_audits(batch_size=100, run_limit=1500)
    assert recovered.records_examined == count
    assert recovered.records_completed == count
    assert recovered.remaining_eligible == 0
    assert await memory_repos.conversations.count_all() == count


@pytest.mark.asyncio
async def test_recovery_isolates_poison_record_and_processes_later_records(memory_repos):
    pipeline = EvaluationPipeline(memory_repos)
    base = await pipeline.process_ingestion(_request("recovery-template", "Hello."), persist=False)
    for conversation_id in ("a-poison", "b-healthy"):
        record = base.model_copy(
            update={
                "conversation_id": conversation_id,
                "request_fingerprint": pipeline._fingerprint_request(
                    _request(conversation_id, "Hello.")
                ),
            }
        )
        await memory_repos.stage_audit_record(record, [], [])

    original_finalize = memory_repos.finalize_audit_record

    async def fail_poison(conversation_id):
        if conversation_id == "a-poison":
            await memory_repos.conversations.begin_persistence_attempt(
                conversation_id, MAX_PERSISTENCE_ATTEMPTS
            )
            raise RuntimeError("poison audit")
        return await original_finalize(conversation_id)

    memory_repos.finalize_audit_record = fail_poison
    result = await memory_repos.recover_incomplete_audits(batch_size=1)
    assert result.records_examined == 2
    assert result.records_failed == 1
    assert result.records_completed == 1
    assert (await memory_repos.conversations.get_by_id("b-healthy")).persistence_state == AuditPersistenceState.COMPLETED
    poison = await memory_repos.conversations.get_by_id("a-poison")
    assert poison.persistence_state == AuditPersistenceState.FAILED
    assert poison.persistence_attempts == 1


@pytest.mark.asyncio
async def test_recovery_quarantines_audit_after_retry_limit(memory_repos):
    pipeline = EvaluationPipeline(memory_repos)
    record = await pipeline.process_ingestion(_request("retry-limit", "Hello."), persist=False)
    await memory_repos.stage_audit_record(record, [], [])
    original_finalize = memory_repos.finalize_audit_record

    async def always_fail(conversation_id):
        await memory_repos.conversations.begin_persistence_attempt(
            conversation_id, MAX_PERSISTENCE_ATTEMPTS
        )
        raise RuntimeError("permanent storage error")

    memory_repos.finalize_audit_record = always_fail
    for _ in range(MAX_PERSISTENCE_ATTEMPTS):
        await memory_repos.conversations.conversations.update_one(
            {"conversation_id": "retry-limit"},
            {"$set": {"persistence_next_retry_at": datetime.now(timezone.utc)}},
        )
        await memory_repos.recover_incomplete_audits()
    final = await memory_repos.conversations.get_by_id("retry-limit")
    assert final.persistence_attempts == MAX_PERSISTENCE_ATTEMPTS
    assert final.persistence_quarantined is True
    assert (await memory_repos.recover_incomplete_audits()).records_examined == 0
    memory_repos.finalize_audit_record = original_finalize


@pytest.mark.asyncio
async def test_repeated_finalization_is_idempotent(memory_repos):
    result = await EvaluationPipeline(memory_repos).process_ingestion(_request("finalize-once"))
    await memory_repos.finalize_audit_record(result.conversation_id)
    assert await memory_repos.db.violations.count_documents({}) == result.violation_count


@pytest.mark.asyncio
async def test_audit_state_transitions_pending_processing_completed(memory_repos):
    pipeline = EvaluationPipeline(memory_repos)
    record = await pipeline.process_ingestion(_request("state-flow"), persist=False)
    staged = await memory_repos.stage_audit_record(record, [], [])
    assert staged.persistence_state == AuditPersistenceState.PROCESSING
    complete = await memory_repos.finalize_audit_record("state-flow")
    assert complete.persistence_state == AuditPersistenceState.COMPLETED


@pytest.mark.asyncio
async def test_failed_persistence_is_distinguishable_from_complete(memory_repos):
    memory_repos.db.violations = FailOnceCollection(["violation_id"], "update_one")
    memory_repos.conversations.violations = memory_repos.db.violations
    with pytest.raises(EvaluationFailureError):
        await EvaluationPipeline(memory_repos).process_ingestion(_request("failed-state"))
    record = await memory_repos.conversations.get_by_id("failed-state")
    assert record.persistence_state == AuditPersistenceState.FAILED
    assert record.persistence_state != AuditPersistenceState.COMPLETED


@pytest.mark.asyncio
async def test_failure_during_staging_state_update_is_recorded(memory_repos):
    memory_repos.db.conversations = FailOnceCollection(["conversation_id"], "update_one")
    memory_repos.conversations.conversations = memory_repos.db.conversations
    with pytest.raises(EvaluationFailureError):
        await EvaluationPipeline(memory_repos).process_ingestion(_request("stage-state-fail"))
    record = await memory_repos.conversations.get_by_id("stage-state-fail")
    assert record.persistence_state == AuditPersistenceState.FAILED
    assert record.persistence_attempts == 1
    assert record.persistence_error == "RuntimeError; details withheld."
    assert record.persistence_quarantined is False


@pytest.mark.asyncio
async def test_retry_does_not_increment_policy_counters_twice(memory_repos):
    service = PolicyService(memory_repos.policies)
    await _policy(service)
    pipeline = EvaluationPipeline(memory_repos)
    request = _request("counter-once", "restricted phrase")
    await pipeline.process_ingestion(request)
    await pipeline.process_ingestion(request)
    policy = await service.get_policy("pol-phase2")
    assert policy.evaluations_count == 1
    assert policy.triggers_count == 1


@pytest.mark.asyncio
async def test_concurrent_audits_do_not_lose_policy_counter_updates(memory_repos):
    service = PolicyService(memory_repos.policies)
    await _policy(service)
    pipeline = EvaluationPipeline(memory_repos)
    await asyncio.gather(*[
        pipeline.process_ingestion(_request(f"counter-{idx}", "restricted phrase"))
        for idx in range(8)
    ])
    policy = await service.get_policy("pol-phase2")
    assert policy.evaluations_count == 8
    assert policy.triggers_count == 8


@pytest.mark.asyncio
async def test_failed_audit_transaction_does_not_increment_policy_counters(memory_repos):
    service = PolicyService(memory_repos.policies)
    await _policy(service)
    memory_repos.db.violations = FailOnceCollection(["violation_id"], "update_one")
    memory_repos.conversations.violations = memory_repos.db.violations
    with pytest.raises(EvaluationFailureError):
        await EvaluationPipeline(memory_repos).process_ingestion(
            _request("counter-fail", "restricted phrase")
        )
    policy = await service.get_policy("pol-phase2")
    assert policy.evaluations_count == 0
    assert policy.triggers_count == 0


@pytest.mark.asyncio
async def test_policy_create_and_initial_version_are_atomic(memory_repos):
    memory_repos.db.policy_versions = FailOnceCollection(operation="insert_one")
    memory_repos.policies.versions = memory_repos.db.policy_versions
    with pytest.raises(RuntimeError, match="injected"):
        await _policy(PolicyService(memory_repos.policies), "pol-create-rollback")
    assert await memory_repos.policies.get_policy("pol-create-rollback") is None
    assert await memory_repos.db.policy_versions.count_documents({}) == 0


@pytest.mark.asyncio
async def test_concurrent_policy_updates_detect_stale_writer(memory_repos):
    service = PolicyService(memory_repos.policies)
    policy = await _policy(service, "pol-cas")
    payloads = [
        PolicyUpdateRequest(name=f"Changed policy {idx}", idempotency_key=f"cas-key-{idx:08d}")
        for idx in range(2)
    ]
    original_get_policy = service.get_policy
    reads = 0
    both_read = asyncio.Event()

    async def synchronized_get_policy(policy_id):
        nonlocal reads
        current = await original_get_policy(policy_id)
        reads += 1
        if reads == 2:
            both_read.set()
        await both_read.wait()
        return current

    service.get_policy = synchronized_get_policy
    outcomes = await asyncio.gather(
        service.update_policy(policy.policy_id, payloads[0]),
        service.update_policy(policy.policy_id, payloads[1]),
        return_exceptions=True,
    )
    assert sum(isinstance(item, PolicyConflictError) for item in outcomes) == 1
    assert (await service.get_policy(policy.policy_id)).version == 2
    assert len(await service.list_versions(policy.policy_id)) == 2


@pytest.mark.asyncio
async def test_stale_policy_expected_version_is_rejected(memory_repos):
    service = PolicyService(memory_repos.policies)
    policy = await _policy(service, "pol-explicit-version")
    await service.update_policy(
        policy.policy_id,
        PolicyUpdateRequest(name="First accepted change", expected_version=1, idempotency_key="expected-version-first"),
    )
    with pytest.raises(PolicyConflictError, match="expected 1"):
        await service.update_policy(
            policy.policy_id,
            PolicyUpdateRequest(name="Stale client change", expected_version=1, idempotency_key="expected-version-stale"),
        )
    assert (await service.get_policy(policy.policy_id)).version == 2


@pytest.mark.asyncio
async def test_policy_version_numbers_advance_once(memory_repos):
    service = PolicyService(memory_repos.policies)
    policy = await _policy(service, "pol-version-sequence")
    updated = await service.update_policy(
        policy.policy_id,
        PolicyUpdateRequest(name="Phase 2 renamed policy", idempotency_key="version-sequence-1"),
    )
    assert updated.version == 2
    assert [item.version for item in await service.list_versions(policy.policy_id)] == [2, 1]


@pytest.mark.asyncio
async def test_failed_policy_update_rolls_back_policy_and_version(memory_repos):
    service = PolicyService(memory_repos.policies)
    policy = await _policy(service, "pol-update-rollback")
    prior_versions = memory_repos.db.policy_versions._docs
    memory_repos.db.policy_versions = FailOnceCollection(operation="insert_one")
    memory_repos.db.policy_versions._docs = prior_versions
    memory_repos.policies.versions = memory_repos.db.policy_versions
    with pytest.raises(RuntimeError, match="injected"):
        await service.update_policy(
            policy.policy_id,
            PolicyUpdateRequest(name="Uncommitted new name", idempotency_key="update-rollback-1"),
        )
    current = await service.get_policy(policy.policy_id)
    assert current.version == 1
    assert current.name == policy.name


@pytest.mark.asyncio
async def test_retried_policy_update_with_same_key_does_not_duplicate_version(memory_repos):
    service = PolicyService(memory_repos.policies)
    policy = await _policy(service, "pol-update-idempotent")
    request = PolicyUpdateRequest(
        name="Committed once", expected_version=1, idempotency_key="retry-update-key-0001"
    )
    first = await service.update_policy(policy.policy_id, request)
    second = await service.update_policy(policy.policy_id, request)
    assert first.version == second.version == 2
    assert len(await service.list_versions(policy.policy_id)) == 2


@pytest.mark.asyncio
async def test_policy_update_key_reused_with_different_payload_conflicts(memory_repos):
    service = PolicyService(memory_repos.policies)
    policy = await _policy(service, "pol-key-payload")
    first = PolicyUpdateRequest(name="Committed once", idempotency_key="payload-key-0001")
    await service.update_policy(policy.policy_id, first)
    with pytest.raises(PolicyConflictError, match="different"):
        await service.update_policy(
            policy.policy_id,
            PolicyUpdateRequest(name="Different mutation", idempotency_key="payload-key-0001"),
        )
    assert (await service.get_policy(policy.policy_id)).name == "Committed once"
    assert len(await service.list_versions(policy.policy_id)) == 2


@pytest.mark.asyncio
async def test_policy_update_fingerprint_distinguishes_omitted_from_explicit_null(memory_repos):
    service = PolicyService(memory_repos.policies)
    policy = await _policy(service, "pol-key-optional-field")
    await service.update_policy(
        policy.policy_id,
        PolicyUpdateRequest(name="One", idempotency_key="optional-field-key-001"),
    )
    with pytest.raises(PolicyConflictError, match="different"):
        await service.update_policy(
            policy.policy_id,
            PolicyUpdateRequest(
                name="One",
                description=None,
                idempotency_key="optional-field-key-001",
            ),
        )


@pytest.mark.asyncio
async def test_policy_create_key_reused_with_different_payload_conflicts(memory_repos):
    service = PolicyService(memory_repos.policies)
    request = PolicyCreateRequest(
        policy_id="pol-create-key-payload",
        name="Initial policy",
        description="Create fingerprint test policy.",
        idempotency_key="create-payload-key-001",
    )
    await service.create_policy(request)
    with pytest.raises(PolicyConflictError, match="different"):
        await service.create_policy(request.model_copy(update={"name": "Changed policy"}))
    assert len(await service.list_versions(request.policy_id)) == 1


@pytest.mark.asyncio
async def test_policy_keys_are_scoped_by_operation_policy_and_actor(memory_repos):
    service = PolicyService(memory_repos.policies)
    one = await _policy(service, "pol-scope-one")
    two = await _policy(service, "pol-scope-two")
    await service.update_policy(
        one.policy_id,
        PolicyUpdateRequest(name="One updated", idempotency_key="shared-key-0001"),
        actor_id="admin-a",
    )
    await service.update_policy(
        two.policy_id,
        PolicyUpdateRequest(name="Two updated", idempotency_key="shared-key-0001"),
        actor_id="admin-a",
    )
    await service.update_policy(
        one.policy_id,
        PolicyUpdateRequest(name="One updated by b", idempotency_key="shared-key-0001"),
        actor_id="admin-b",
    )
    await service.toggle_policy(
        one.policy_id,
        PolicyToggleRequest(enabled=False, idempotency_key="shared-key-0001"),
        actor_id="admin-a",
    )
    assert (await service.get_policy(one.policy_id)).version == 4
    assert (await service.get_policy(two.policy_id)).version == 2


@pytest.mark.asyncio
async def test_policy_same_key_concurrent_identical_update_replays(memory_repos):
    service = PolicyService(memory_repos.policies)
    policy = await _policy(service, "pol-concurrent-key")
    request = PolicyUpdateRequest(
        name="One concurrent update", expected_version=1, idempotency_key="concurrent-key-001"
    )
    first, second = await asyncio.gather(
        service.update_policy(policy.policy_id, request),
        service.update_policy(policy.policy_id, request),
    )
    assert first.version == second.version == 2
    assert len(await service.list_versions(policy.policy_id)) == 2


def test_policy_mutation_keys_reject_missing_empty_and_null():
    valid = {"name": "Key validation", "description": "Check request key semantics."}
    with pytest.raises(ValidationError):
        PolicyCreateRequest(**valid)
    with pytest.raises(ValidationError):
        PolicyCreateRequest(**valid, idempotency_key="")
    with pytest.raises(ValidationError):
        PolicyCreateRequest(**valid, idempotency_key="        ")
    with pytest.raises(ValidationError):
        PolicyCreateRequest(**valid, idempotency_key=None)


@pytest.mark.asyncio
async def test_failed_policy_delete_rolls_back_version_and_current_policy(memory_repos):
    service = PolicyService(memory_repos.policies)
    policy = await _policy(service, "pol-delete-rollback")
    prior_policies = memory_repos.db.policies._docs
    memory_repos.db.policies = FailOnceCollection(["policy_id"], "update_one")
    memory_repos.db.policies._docs = prior_policies
    memory_repos.policies.policies = memory_repos.db.policies
    with pytest.raises(RuntimeError, match="injected"):
        await service.delete_policy(policy.policy_id, idempotency_key="delete-rollback-key-001")
    assert await service.get_policy(policy.policy_id)
    assert len(await service.list_versions(policy.policy_id)) == 1


@pytest.mark.asyncio
async def test_retried_policy_delete_does_not_add_another_version(memory_repos):
    service = PolicyService(memory_repos.policies)
    policy = await _policy(service, "pol-delete-retry")
    assert await service.delete_policy(policy.policy_id, idempotency_key="delete-retry-key-001")
    assert await service.delete_policy(policy.policy_id, idempotency_key="delete-retry-key-001")
    versions = await service.list_versions(policy.policy_id)
    assert [item.version for item in versions] == [2, 1]


@pytest.mark.asyncio
async def test_retried_policy_create_with_same_key_returns_original(memory_repos):
    service = PolicyService(memory_repos.policies)
    request = PolicyCreateRequest(
        policy_id="pol-create-retry",
        name="Create retry policy",
        description="One version should be recorded for this retry.",
        framework=PolicyFramework.INTERNAL,
        idempotency_key="create-retry-key-001",
    )
    first = await service.create_policy(request)
    second = await service.create_policy(request)
    assert first.policy_id == second.policy_id
    assert len(await service.list_versions(first.policy_id)) == 1
