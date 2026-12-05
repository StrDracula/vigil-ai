"""Real MongoDB transaction tests; set VIGIL_TEST_MONGODB_URI to a disposable replica set."""

import asyncio
import os
import uuid

import pytest
import pytest_asyncio
from motor.motor_asyncio import AsyncIOMotorClient

from pymongo.errors import DuplicateKeyError

from app.core.exceptions import ConversationConflictError, EvaluationFailureError, PolicyConflictError
from app.database.mongo import MongoManager
from app.database.repositories import MAX_PERSISTENCE_ATTEMPTS, RepositoryContainer
from app.models.conversation import ConversationIngestRequest, TranscriptTurn
from app.models.enums import PolicyFramework, Severity, SpeakerRole, ViolationCategory
from app.models.policy import PolicyCreateRequest, PolicyUpdateRequest
from app.services.pipeline import EvaluationPipeline
from app.services.policy_service import PolicyService


MONGODB_URI = os.getenv("VIGIL_TEST_MONGODB_URI")
pytestmark = pytest.mark.skipif(
    not MONGODB_URI,
    reason="Set VIGIL_TEST_MONGODB_URI to a disposable MongoDB replica set.",
)


@pytest_asyncio.fixture
async def mongo_repos():
    db_name = f"vigil_phase2_{uuid.uuid4().hex}"
    manager = MongoManager(MONGODB_URI, db_name)
    db = await manager.connect()
    repos = RepositoryContainer(db)
    try:
        yield repos
    finally:
        await db.drop_collection("conversations")
        await db.drop_collection("violations")
        await db.drop_collection("policies")
        await db.drop_collection("policy_versions")
        await db.drop_collection("evaluation_failures")
        await manager.disconnect()
        cleanup_client = AsyncIOMotorClient(MONGODB_URI)
        await cleanup_client.drop_database(db_name)
        cleanup_client.close()


class FailAfterMongoWrite:
    """Proxy a Mongo collection and throw after a selected successful write."""

    def __init__(self, collection, operation, fail_after=1):
        self.collection = collection
        self.operation = operation
        self.fail_after = fail_after
        self.calls = 0

    def __getattr__(self, name):
        return getattr(self.collection, name)

    async def _after(self, result):
        self.calls += 1
        if self.calls == self.fail_after:
            raise RuntimeError("injected Mongo write failure")
        return result

    async def update_one(self, *args, **kwargs):
        result = await self.collection.update_one(*args, **kwargs)
        if self.operation == "update_one":
            return await self._after(result)
        return result

    async def insert_one(self, *args, **kwargs):
        result = await self.collection.insert_one(*args, **kwargs)
        if self.operation == "insert_one":
            return await self._after(result)
        return result


class FailSelectedViolationWrite:
    def __init__(self, collection, violation_ids):
        self.collection = collection
        self.violation_ids = set(violation_ids)
        self.failed = False

    def __getattr__(self, name):
        return getattr(self.collection, name)

    async def update_one(self, flt, update, **kwargs):
        result = await self.collection.update_one(flt, update, **kwargs)
        if not self.failed and flt.get("violation_id") in self.violation_ids:
            self.failed = True
            raise RuntimeError("injected poison audit projection failure")
        return result

async def _create_policy(service, policy_id):
    return await service.create_policy(
        PolicyCreateRequest(
            policy_id=policy_id,
            name="Mongo phase two policy",
            description="Used by Mongo transaction integration tests.",
            framework=PolicyFramework.INTERNAL,
            category=ViolationCategory.POLICY_COMPLIANCE,
            severity=Severity.HIGH,
            prohibited_phrases=["restricted phrase"],
            idempotency_key=f"mongo-create-{policy_id}",
        )
    )


def _request(conversation_id, text="Your SSN is 412-88-9043 and CVV is 847."):
    return ConversationIngestRequest(
        conversation_id=conversation_id,
        agent_id="agent-wire-ops-04",
        duration_seconds=20,
        transcript=[
            TranscriptTurn(
                turn_index=0,
                speaker=SpeakerRole.AGENT,
                text=text,
            )
        ],
    )


@pytest.mark.asyncio
async def test_mongo_deployment_is_replica_set_and_indexes_exist(mongo_repos):
    hello = await mongo_repos.db.client.admin.command("hello")
    assert hello.get("setName") or hello.get("msg") == "isdbgrid"
    index_names = {item["name"] async for item in mongo_repos.db.conversations.list_indexes()}
    assert "conversation_id_1" in index_names
    assert "persistence_state_1_evaluated_at_1_conversation_id_1" in index_names
    version_indexes = await mongo_repos.db.policy_versions.index_information()
    idempotency_index = version_indexes["idempotency_scope_1_idempotency_key_1"]
    assert idempotency_index["unique"] is True
    assert idempotency_index["partialFilterExpression"] == {
        "idempotency_scope": {"$type": "string", "$gt": ""},
        "idempotency_key": {"$type": "string", "$gt": ""},
    }


@pytest.mark.asyncio
async def test_mongo_concurrent_duplicate_ingestion_is_exactly_once(mongo_repos):
    pipeline = EvaluationPipeline(mongo_repos)
    results = await asyncio.gather(
        pipeline.process_ingestion(_request("mongo-duplicate")),
        pipeline.process_ingestion(_request("mongo-duplicate")),
    )
    record = await mongo_repos.conversations.get_by_id("mongo-duplicate")
    assert record.persistence_state.value == "completed"
    assert sum(item.idempotent_replay for item in results) == 1
    assert await mongo_repos.db.conversations.count_documents({"conversation_id": "mongo-duplicate"}) == 1
    assert await mongo_repos.db.violations.count_documents({"conversation_id": "mongo-duplicate"}) == record.violation_count


@pytest.mark.asyncio
async def test_mongo_concurrent_conflicting_ingestion_rejects_one_payload(mongo_repos):
    pipeline = EvaluationPipeline(mongo_repos)
    results = await asyncio.gather(
        pipeline.process_ingestion(_request("mongo-conflict", "First transcript.")),
        pipeline.process_ingestion(_request("mongo-conflict", "Different transcript.")),
        return_exceptions=True,
    )
    assert sum(isinstance(result, ConversationConflictError) for result in results) == 1
    assert sum(not isinstance(result, Exception) for result in results) == 1
    record = await mongo_repos.conversations.get_by_id("mongo-conflict")
    assert record.persistence_state.value == "completed"
    assert await mongo_repos.db.conversations.count_documents({"conversation_id": "mongo-conflict"}) == 1
    assert await mongo_repos.db.violations.count_documents({"conversation_id": "mongo-conflict"}) == record.violation_count


@pytest.mark.asyncio
async def test_mongo_transaction_rolls_back_partial_violation_projection(mongo_repos):
    original = mongo_repos.conversations.violations
    mongo_repos.conversations.violations = FailAfterMongoWrite(original, "update_one", fail_after=1)
    pipeline = EvaluationPipeline(mongo_repos)
    with pytest.raises(EvaluationFailureError):
        await pipeline.process_ingestion(_request("mongo-partial"))
    assert await original.count_documents({"conversation_id": "mongo-partial"}) == 0
    staged = await mongo_repos.conversations.get_by_id("mongo-partial")
    assert staged.persistence_state.value == "failed"

    mongo_repos.conversations.violations = original
    recovered = await pipeline.process_ingestion(_request("mongo-partial"))
    assert recovered.persistence_state.value == "completed"
    assert await original.count_documents({"conversation_id": "mongo-partial"}) == recovered.violation_count


@pytest.mark.asyncio
async def test_mongo_staging_state_update_failure_is_recorded(mongo_repos):
    original = mongo_repos.conversations.conversations
    mongo_repos.conversations.conversations = FailAfterMongoWrite(original, "update_one")
    with pytest.raises(EvaluationFailureError):
        await EvaluationPipeline(mongo_repos).process_ingestion(_request("mongo-stage-state-fail"))
    staged = await mongo_repos.conversations.get_by_id("mongo-stage-state-fail")
    assert staged.persistence_state.value == "failed"
    assert staged.persistence_attempts == 1
    assert staged.persistence_error == "RuntimeError; details withheld."
    mongo_repos.conversations.conversations = original


@pytest.mark.asyncio
async def test_mongo_commit_response_loss_replays_completed_audit(mongo_repos):
    pipeline = EvaluationPipeline(mongo_repos)
    request = _request("mongo-commit-response-loss")
    original_finalize = mongo_repos.finalize_audit_record

    async def commit_then_lose_response(conversation_id):
        await original_finalize(conversation_id)
        raise RuntimeError("simulated lost response after commit")

    mongo_repos.finalize_audit_record = commit_then_lose_response
    with pytest.raises(EvaluationFailureError):
        await pipeline.process_ingestion(request)
    mongo_repos.finalize_audit_record = original_finalize
    replay = await pipeline.process_ingestion(request)
    assert replay.persistence_state.value == "completed"
    assert replay.idempotent_replay is True
    assert await mongo_repos.db.violations.count_documents({"conversation_id": request.conversation_id}) == replay.violation_count


async def _configure_failpoint_or_skip(mongo_repos, data, mode=None):
    try:
        await mongo_repos.db.client.admin.command(
            {
                "configureFailPoint": "failCommand",
                "mode": mode or {"times": 1},
                "data": data,
            }
        )
    except Exception as exc:
        pytest.skip(f"MongoDB failCommand failpoint unavailable: {exc}")


async def _disable_failpoint(mongo_repos):
    await mongo_repos.db.client.admin.command(
        {"configureFailPoint": "failCommand", "mode": "off"}
    )


@pytest.mark.asyncio
async def test_mongo_transient_transaction_error_retries_transaction(mongo_repos):
    pipeline = EvaluationPipeline(mongo_repos)
    request = _request("mongo-transient-txn")
    staged = await pipeline.process_ingestion(request, persist=False)
    await mongo_repos.stage_audit_record(staged, [], [])
    original_begin = mongo_repos.conversations.begin_persistence_attempt

    async def begin_then_inject_transaction_error(conversation_id, max_attempts):
        result = await original_begin(conversation_id, max_attempts)
        await _configure_failpoint_or_skip(
            mongo_repos,
            {
                "failCommands": ["update"],
                "errorCode": 112,
                "errorLabels": ["TransientTransactionError"],
            },
        )
        return result

    mongo_repos.conversations.begin_persistence_attempt = begin_then_inject_transaction_error
    try:
        result = await mongo_repos.finalize_audit_record(request.conversation_id)
    finally:
        await _disable_failpoint(mongo_repos)
    assert result.persistence_state.value == "completed"


@pytest.mark.asyncio
async def test_mongo_unknown_commit_result_retries_commit_before_return(mongo_repos):
    pipeline = EvaluationPipeline(mongo_repos)
    request = _request("mongo-unknown-commit")
    staged = await pipeline.process_ingestion(request, persist=False)
    await mongo_repos.stage_audit_record(staged, [], [])
    await _configure_failpoint_or_skip(
        mongo_repos,
        {
            "failCommands": ["commitTransaction"],
            "errorCode": 64,
            "errorLabels": ["UnknownTransactionCommitResult"],
        },
    )
    try:
        result = await mongo_repos.finalize_audit_record(request.conversation_id)
    finally:
        await _disable_failpoint(mongo_repos)
    stored = await mongo_repos.conversations.get_by_id(request.conversation_id)
    assert result.persistence_state.value == stored.persistence_state.value == "completed"


@pytest.mark.asyncio
async def test_mongo_policy_create_rolls_back_if_version_insert_fails(mongo_repos):
    service = PolicyService(mongo_repos.policies)
    original = mongo_repos.policies.versions
    mongo_repos.policies.versions = FailAfterMongoWrite(original, "insert_one")
    with pytest.raises(RuntimeError, match="injected"):
        await _create_policy(service, "mongo-create-rollback")
    assert await mongo_repos.policies.get_policy("mongo-create-rollback") is None
    assert await original.count_documents({"policy_id": "mongo-create-rollback"}) == 0


@pytest.mark.asyncio
async def test_mongo_policy_compare_and_swap_rejects_stale_concurrent_update(mongo_repos):
    service = PolicyService(mongo_repos.policies)
    policy = await _create_policy(service, "mongo-policy-cas")
    original_get = service.get_policy
    calls = 0
    both_read = asyncio.Event()

    async def synchronized_get(policy_id):
        nonlocal calls
        result = await original_get(policy_id)
        calls += 1
        if calls == 2:
            both_read.set()
        await both_read.wait()
        return result

    service.get_policy = synchronized_get
    results = await asyncio.gather(
        service.update_policy(
            policy.policy_id,
            PolicyUpdateRequest(name="First writer", idempotency_key="mongo-cas-key-0001"),
        ),
        service.update_policy(
            policy.policy_id,
            PolicyUpdateRequest(name="Stale writer", idempotency_key="mongo-cas-key-0002"),
        ),
        return_exceptions=True,
    )
    assert sum(isinstance(item, PolicyConflictError) for item in results) == 1
    assert (await original_get(policy.policy_id)).version == 2
    assert await mongo_repos.db.policy_versions.count_documents({"policy_id": policy.policy_id}) == 2


@pytest.mark.asyncio
async def test_mongo_concurrent_audits_commit_policy_counters_once(mongo_repos):
    service = PolicyService(mongo_repos.policies)
    policy = await _create_policy(service, "mongo-counter-policy")
    pipeline = EvaluationPipeline(mongo_repos)
    requests = [
        ConversationIngestRequest(
            conversation_id=f"mongo-counter-{idx}",
            agent_id="agent-wire-ops-04",
            duration_seconds=20,
            transcript=[
                TranscriptTurn(
                    turn_index=0,
                    speaker=SpeakerRole.AGENT,
                    text="restricted phrase",
                )
            ],
        )
        for idx in range(6)
    ]
    await asyncio.gather(*(pipeline.process_ingestion(request) for request in requests))
    current = await service.get_policy(policy.policy_id)
    assert current.evaluations_count == 6
    assert current.triggers_count == 6


@pytest.mark.asyncio
async def test_mongo_recovery_and_ingestion_race_finalize_once(mongo_repos):
    service = PolicyService(mongo_repos.policies)
    policy = await _create_policy(service, "mongo-recovery-race-policy")
    pipeline = EvaluationPipeline(mongo_repos)
    request = _request("mongo-recovery-race", "restricted phrase")
    staged = await pipeline.process_ingestion(request, persist=False)
    await mongo_repos.stage_audit_record(
        staged,
        evaluated_policy_ids=[policy.policy_id],
        triggered_policy_ids=[policy.policy_id],
    )

    recovery, ingestion = await asyncio.gather(
        pipeline.recover_incomplete_audits(),
        pipeline.process_ingestion(request),
    )
    record = await mongo_repos.conversations.get_by_id(request.conversation_id)
    current_policy = await service.get_policy(policy.policy_id)
    assert record.persistence_state.value == "completed"
    assert await mongo_repos.db.violations.count_documents({"conversation_id": request.conversation_id}) == record.violation_count
    assert current_policy.evaluations_count == 1
    assert current_policy.triggers_count == 1
    assert ingestion.persistence_state.value == "completed"
    assert recovery.records_completed + recovery.records_skipped <= 1


@pytest.mark.asyncio
async def test_mongo_recovery_poison_record_does_not_block_healthy_audit(mongo_repos):
    service = PolicyService(mongo_repos.policies)
    policy = await _create_policy(service, "mongo-recovery-poison-policy")
    pipeline = EvaluationPipeline(mongo_repos)
    poison_payload = _request("a-mongo-poison", "restricted phrase")
    healthy_payload = _request("b-mongo-healthy", "restricted phrase")
    for payload in (poison_payload, healthy_payload):
        staged = await pipeline.process_ingestion(payload, persist=False)
        await mongo_repos.stage_audit_record(
            staged,
            evaluated_policy_ids=[policy.policy_id],
            triggered_policy_ids=[policy.policy_id],
        )
    poison = await mongo_repos.conversations.get_by_id(poison_payload.conversation_id)
    original = mongo_repos.conversations.violations
    mongo_repos.conversations.violations = FailSelectedViolationWrite(
        original, [violation.violation_id for violation in poison.violations]
    )
    result = await mongo_repos.recover_incomplete_audits(batch_size=1)
    mongo_repos.conversations.violations = original
    assert result.records_examined == 2
    assert result.records_failed == 1
    assert result.records_completed == 1
    assert (await mongo_repos.conversations.get_by_id("a-mongo-poison")).persistence_state.value == "failed"
    assert (await mongo_repos.conversations.get_by_id("b-mongo-healthy")).persistence_state.value == "completed"
    current = await service.get_policy(policy.policy_id)
    assert current.evaluations_count == current.triggers_count == 1


@pytest.mark.asyncio
async def test_mongo_recovery_drains_backlog_in_multiple_batches(mongo_repos):
    pipeline = EvaluationPipeline(mongo_repos)
    base = await pipeline.process_ingestion(_request("mongo-backlog-template", "Hello."), persist=False)
    total = 1001
    for idx in range(total):
        conversation_id = f"mongo-backlog-{idx:04d}"
        record = base.model_copy(
            update={
                "conversation_id": conversation_id,
                "request_fingerprint": pipeline._fingerprint_request(_request(conversation_id, "Hello.")),
            }
        )
        await mongo_repos.stage_audit_record(record, [], [])

    result = await mongo_repos.recover_incomplete_audits(batch_size=100, run_limit=1500)
    assert result.records_examined == total
    assert result.records_completed == total
    assert result.remaining_eligible == 0
    assert await mongo_repos.db.conversations.count_documents({"persistence_state": "completed"}) == total


@pytest.mark.asyncio
async def test_mongo_policy_idempotency_index_allows_scope_and_excludes_missing_null(mongo_repos):
    versions = mongo_repos.db.policy_versions
    await versions.insert_one({"policy_id": "scope-a", "version": 1, "idempotency_scope": "a", "idempotency_key": "shared-key"})
    await versions.insert_one({"policy_id": "scope-b", "version": 1, "idempotency_scope": "b", "idempotency_key": "shared-key"})
    await versions.insert_one({"policy_id": "missing-one", "version": 1})
    await versions.insert_one({"policy_id": "missing-two", "version": 1})
    await versions.insert_one({"policy_id": "null-one", "version": 1, "idempotency_scope": None, "idempotency_key": None})
    await versions.insert_one({"policy_id": "null-two", "version": 1, "idempotency_scope": None, "idempotency_key": None})
    await versions.insert_one({"policy_id": "empty-one", "version": 1, "idempotency_scope": "", "idempotency_key": ""})
    await versions.insert_one({"policy_id": "empty-two", "version": 1, "idempotency_scope": "", "idempotency_key": ""})
    with pytest.raises(DuplicateKeyError):
        await versions.insert_one({"policy_id": "scope-a-duplicate", "version": 1, "idempotency_scope": "a", "idempotency_key": "shared-key"})


@pytest.mark.asyncio
async def test_mongo_legacy_policy_key_migration_fails_closed(mongo_repos):
    service = PolicyService(mongo_repos.policies)
    policy = await _create_policy(service, "mongo-legacy-idempotency")
    versions = mongo_repos.db.policy_versions
    await versions.drop_index("idempotency_scope_1_idempotency_key_1")
    await versions.update_one(
        {"policy_id": policy.policy_id, "version": 1},
        {"$unset": {"idempotency_scope": "", "request_fingerprint": ""}},
    )
    await versions.create_index([("idempotency_key", 1)], unique=True, sparse=True)
    manager = MongoManager(MONGODB_URI, mongo_repos.db.name)
    manager.db = mongo_repos.db
    await manager.ensure_indexes()
    legacy = await versions.find_one({"policy_id": policy.policy_id, "version": 1})
    assert legacy["idempotency_scope"] == "__legacy__"
    assert legacy["request_fingerprint"] is None
    assert "idempotency_key_1" not in await versions.index_information()
    request = PolicyCreateRequest(
        policy_id=policy.policy_id,
        name="Mongo phase two policy",
        description="Used by Mongo transaction integration tests.",
        framework=PolicyFramework.INTERNAL,
        category=ViolationCategory.POLICY_COMPLIANCE,
        severity=Severity.HIGH,
        prohibited_phrases=["restricted phrase"],
        idempotency_key=f"mongo-create-{policy.policy_id}",
    )
    with pytest.raises(PolicyConflictError, match="different or unverifiable"):
        await service.create_policy(request)


@pytest.mark.asyncio
async def test_mongo_concurrent_policy_same_key_is_exactly_once(mongo_repos):
    service = PolicyService(mongo_repos.policies)
    policy = await _create_policy(service, "mongo-same-key-policy")
    request = PolicyUpdateRequest(
        name="Committed once",
        expected_version=1,
        idempotency_key="mongo-same-request-key-0001",
    )
    results = await asyncio.gather(
        service.update_policy(policy.policy_id, request),
        service.update_policy(policy.policy_id, request),
    )
    assert [item.version for item in results] == [2, 2]
    assert await mongo_repos.db.policy_versions.count_documents({"policy_id": policy.policy_id}) == 2


@pytest.mark.asyncio
async def test_mongo_literal_search_escapes_regex_and_uses_bounded_queries(mongo_repos):
    pipeline = EvaluationPipeline(repos=mongo_repos)
    request = ConversationIngestRequest(
        conversation_id="mongo-literal-search-check",
        agent_id="mongo-search-agent",
        duration_seconds=10,
        transcript=[
            TranscriptTurn(turn_index=0, speaker=SpeakerRole.AGENT, text="Literal search text.")
        ],
    )
    await pipeline.process_ingestion(request, persist=True, policies_override=[])

    regex_like, regex_like_total = await mongo_repos.conversations.list_conversations(search="^")
    literal, literal_total = await mongo_repos.conversations.list_conversations(
        search="mongo-literal-search-check"
    )
    assert regex_like == []
    assert regex_like_total == 0
    assert literal_total == 1
    assert literal[0].conversation_id == request.conversation_id

    from app.core.exceptions import SearchQueryTooLongError

    with pytest.raises(SearchQueryTooLongError):
        await mongo_repos.conversations.list_conversations(search="x" * 257)
