"""Async repositories abstracting MongoDB persistence for VIGIL AI."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import re
import time
from typing import Any, Dict, List, Optional, Tuple
from pymongo import DESCENDING
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.exceptions import DuplicateConversationError
from app.core.exceptions import PolicyConflictError
from app.core.exceptions import SearchQueryTooLongError
from app.core.config import get_settings
from app.core.safe_errors import safe_error_summary
from app.models.conversation import ConversationAuditRecord
from app.models.enums import AuditPersistenceState
from app.models.failure import EvaluationFailureRecord
from app.models.lab import LabRunResult
from app.models.policy import PolicyRecord, PolicyVersionRecord
from app.models.simulator import SimulationJobRecord
from app.core.logging import get_logger

logger = get_logger(__name__)

RECOVERY_BATCH_SIZE = 100
RECOVERY_RUN_LIMIT = 5000
MAX_PERSISTENCE_ATTEMPTS = 5
LEGACY_POLICY_IDEMPOTENCY_SCOPE = "__legacy__"


async def _run_transaction(client: Any, callback: Any) -> Any:
    """Run a transaction with retries for transient work and uncertain commits."""
    async with await client.start_session() as session:
        if not hasattr(session, "start_transaction"):
            return await session.with_transaction(callback)
        started = time.monotonic()
        while True:
            session.start_transaction()
            try:
                result = await callback(session)
            except Exception as exc:
                if session.in_transaction:
                    try:
                        await session.abort_transaction()
                    except Exception as abort_exc:
                        logger.error(
                            "mongo_transaction_abort_failed",
                            error_type=type(abort_exc).__name__,
                        )
                        raise exc
                if (
                    isinstance(exc, PyMongoError)
                    and exc.has_error_label("TransientTransactionError")
                    and time.monotonic() - started < 120
                ):
                    continue
                raise

            if not session.in_transaction:
                return result
            while True:
                try:
                    await session.commit_transaction()
                except PyMongoError as exc:
                    elapsed = time.monotonic() - started
                    if (
                        exc.has_error_label("UnknownTransactionCommitResult")
                        and elapsed < 120
                        and getattr(exc, "code", None) != 50
                    ):
                        continue
                    if (
                        exc.has_error_label("TransientTransactionError")
                        and elapsed < 120
                    ):
                        break
                    raise
                return result


@dataclass(frozen=True)
class RecoveryResult:
    records_examined: int = 0
    records_completed: int = 0
    records_skipped: int = 0
    records_failed: int = 0
    records_deferred: int = 0
    remaining_eligible: int = 0


class RepositoryContainer:
    """Groups all domain repositories sharing the same database handle."""

    def __init__(self, db: Any) -> None:
        self.db = db
        self.client = db.client
        self.conversations = ConversationRepository(db)
        self.policies = PolicyRepository(db)
        self.failures = FailureRepository(db)
        self.lab = LabRepository(db)
        self.simulations = SimulationRepository(db)

    async def stage_audit_record(
        self,
        record: ConversationAuditRecord,
        evaluated_policy_ids: List[str],
        triggered_policy_ids: List[str],
    ) -> ConversationAuditRecord:
        return await self.conversations.stage_audit_record(
            record, evaluated_policy_ids, triggered_policy_ids
        )

    async def finalize_audit_record(self, conversation_id: str) -> ConversationAuditRecord:
        collection = self.conversations.conversations
        claimed = await self.conversations.begin_persistence_attempt(
            conversation_id, MAX_PERSISTENCE_ATTEMPTS
        )
        if not claimed:
            existing = await self.conversations.get_by_id(conversation_id)
            if existing is None:
                raise LookupError(f"Audit '{conversation_id}' is not staged.")
            if existing.persistence_state == AuditPersistenceState.COMPLETED:
                return existing
            raise RuntimeError(
                f"Audit '{conversation_id}' is quarantined after "
                f"{existing.persistence_attempts} persistence attempts."
            )

        async def finalize(session: Any) -> ConversationAuditRecord:
            doc = await collection.find_one({"conversation_id": conversation_id}, session=session)
            if doc is None:
                raise LookupError(f"Audit '{conversation_id}' is not staged.")
            doc.pop("_id", None)
            record = ConversationAuditRecord.model_validate(doc)
            if record.persistence_state == AuditPersistenceState.COMPLETED:
                return record

            claim = await collection.update_one(
                {
                    "conversation_id": conversation_id,
                    "persistence_state": {"$ne": AuditPersistenceState.COMPLETED.value},
                },
                {
                    "$set": {
                        "persistence_state": AuditPersistenceState.PROCESSING.value,
                        "persistence_error": None,
                    },
                },
                session=session,
            )
            if claim.matched_count != 1:
                latest = await collection.find_one(
                    {"conversation_id": conversation_id}, session=session
                )
                if latest and latest.get("persistence_state") == AuditPersistenceState.COMPLETED.value:
                    return ConversationAuditRecord.model_validate(
                        {k: v for k, v in latest.items() if k != "_id"}
                    )
                raise RuntimeError(f"Audit '{conversation_id}' could not be claimed for completion.")
            for violation in record.violations:
                violation_doc = violation.model_dump(mode="python")
                await self.conversations.violations.update_one(
                    {"violation_id": violation.violation_id},
                    {"$setOnInsert": violation_doc},
                    upsert=True,
                    session=session,
                )

            await self.policies.increment_execution_stats(
                evaluated_policy_ids=record.evaluated_policy_ids,
                triggered_policy_ids=record.triggered_policy_ids,
                timestamp=record.evaluated_at,
                session=session,
            )

            result = await collection.update_one(
                {
                    "conversation_id": conversation_id,
                    "persistence_state": {"$ne": AuditPersistenceState.COMPLETED.value},
                },
                {
                    "$set": {
                        "persistence_state": AuditPersistenceState.COMPLETED.value,
                        "persistence_error": None,
                        "persistence_next_retry_at": None,
                        "persistence_quarantined": False,
                    }
                },
                session=session,
            )
            if result.matched_count != 1:
                latest = await collection.find_one(
                    {"conversation_id": conversation_id}, session=session
                )
                if not latest or latest.get("persistence_state") != AuditPersistenceState.COMPLETED.value:
                    raise RuntimeError(f"Audit '{conversation_id}' could not be marked completed.")
            record.persistence_state = AuditPersistenceState.COMPLETED
            record.persistence_error = None
            return record

        return await _run_transaction(self.client, finalize)

    async def mark_audit_failed(
        self, conversation_id: str, error: str, count_attempt: bool = False
    ) -> None:
        if count_attempt:
            await self.conversations.begin_persistence_attempt(
                conversation_id, MAX_PERSISTENCE_ATTEMPTS
            )
        record = await self.conversations.get_by_id(conversation_id)
        if record is None or record.persistence_state == AuditPersistenceState.COMPLETED:
            return
        attempts = record.persistence_attempts
        quarantined = attempts >= MAX_PERSISTENCE_ATTEMPTS
        delay_seconds = min(30 * (2 ** max(0, attempts - 1)), 3600)
        await self.conversations.set_persistence_failure(
            conversation_id,
            error[:500],
            datetime.now(timezone.utc) + timedelta(seconds=delay_seconds),
            quarantined,
        )

    async def recover_incomplete_audits(
        self,
        batch_size: int = RECOVERY_BATCH_SIZE,
        run_limit: int = RECOVERY_RUN_LIMIT,
    ) -> RecoveryResult:
        examined = completed = skipped = failed = 0
        excluded_ids: set[str] = set()
        while examined < run_limit:
            records = await self.conversations.list_incomplete_audits(
                limit=min(batch_size, run_limit - examined),
                max_attempts=MAX_PERSISTENCE_ATTEMPTS,
                now=datetime.now(timezone.utc),
                exclude_ids=list(excluded_ids),
            )
            if not records:
                break
            for record in records:
                excluded_ids.add(record.conversation_id)
                examined += 1
                try:
                    result = await self.finalize_audit_record(record.conversation_id)
                    if result.persistence_state == AuditPersistenceState.COMPLETED:
                        if result.persistence_attempts == record.persistence_attempts:
                            skipped += 1
                        else:
                            completed += 1
                except Exception as exc:
                    failed += 1
                    try:
                        await self.mark_audit_failed(
                            record.conversation_id, safe_error_summary(exc)
                        )
                    except Exception as state_exc:
                        logger.error(
                            "incomplete_audit_recovery_state_update_failed",
                            error_type=type(state_exc).__name__,
                        )
                    try:
                        current = await self.conversations.get_by_id(record.conversation_id)
                    except Exception as read_exc:
                        current = None
                        logger.error(
                            "incomplete_audit_recovery_state_read_failed",
                            error_type=type(read_exc).__name__,
                        )
                    logger.error(
                        "incomplete_audit_recovery_failed",
                        attempts=current.persistence_attempts if current else None,
                        quarantined=current.persistence_quarantined if current else None,
                        error_type=type(exc).__name__,
                    )
            if examined >= run_limit:
                break
        remaining = await self.conversations.count_eligible_incomplete_audits(
            max_attempts=MAX_PERSISTENCE_ATTEMPTS,
            now=datetime.now(timezone.utc),
        )
        deferred = await self.conversations.count_quarantined_audits()
        return RecoveryResult(
            records_examined=examined,
            records_completed=completed,
            records_skipped=skipped,
            records_failed=failed,
            records_deferred=deferred,
            remaining_eligible=remaining,
        )


class ConversationRepository:
    """Persistence and query methods for evaluated conversations and violations."""

    def __init__(self, db: Any) -> None:
        self.conversations = db.conversations
        self.violations = db.violations

    async def stage_audit_record(
        self,
        record: ConversationAuditRecord,
        evaluated_policy_ids: List[str],
        triggered_policy_ids: List[str],
    ) -> ConversationAuditRecord:
        staged = record.model_copy(
            update={
                "persistence_state": AuditPersistenceState.PENDING,
                "persistence_error": None,
                "evaluated_policy_ids": sorted(set(evaluated_policy_ids)),
                "triggered_policy_ids": sorted(set(triggered_policy_ids)),
            }
        )
        doc = staged.model_dump(mode="python")
        doc["request_fingerprint"] = record.request_fingerprint
        doc["transcript_search_blob"] = " ".join(turn.text for turn in staged.transcript)
        try:
            await self.conversations.insert_one(doc)
        except DuplicateKeyError as exc:
            raise DuplicateConversationError(
                f"Conversation '{record.conversation_id}' already audited."
            ) from exc
        await self.set_persistence_state(record.conversation_id, AuditPersistenceState.PROCESSING)
        staged.persistence_state = AuditPersistenceState.PROCESSING
        return staged

    async def set_persistence_state(
        self,
        conversation_id: str,
        state: AuditPersistenceState,
        error: Optional[str] = None,
    ) -> None:
        await self.conversations.update_one(
            {
                "conversation_id": conversation_id,
                "persistence_state": {"$ne": AuditPersistenceState.COMPLETED.value},
            },
            {"$set": {"persistence_state": state.value, "persistence_error": error}},
        )

    async def begin_persistence_attempt(self, conversation_id: str, max_attempts: int) -> bool:
        result = await self.conversations.update_one(
            {
                "conversation_id": conversation_id,
                "persistence_state": {"$ne": AuditPersistenceState.COMPLETED.value},
                "persistence_quarantined": {"$ne": True},
                "persistence_attempts": {"$lt": max_attempts},
            },
            {"$inc": {"persistence_attempts": 1}},
        )
        return result.matched_count == 1

    async def set_persistence_failure(
        self,
        conversation_id: str,
        error: str,
        next_retry_at: datetime,
        quarantined: bool,
    ) -> None:
        await self.conversations.update_one(
            {
                "conversation_id": conversation_id,
                "persistence_state": {"$ne": AuditPersistenceState.COMPLETED.value},
            },
            {
                "$set": {
                    "persistence_state": AuditPersistenceState.FAILED.value,
                    "persistence_error": error,
                    "persistence_next_retry_at": next_retry_at,
                    "persistence_quarantined": quarantined,
                }
            },
        )

    def _incomplete_filter(self, max_attempts: int, now: datetime) -> Dict[str, Any]:
        return {
            "persistence_state": {"$in": [
                AuditPersistenceState.PENDING.value,
                AuditPersistenceState.PROCESSING.value,
                AuditPersistenceState.FAILED.value,
            ]},
            "persistence_attempts": {"$lt": max_attempts},
            "persistence_quarantined": {"$ne": True},
            "$or": [
                {"persistence_next_retry_at": {"$exists": False}},
                {"persistence_next_retry_at": None},
                {"persistence_next_retry_at": {"$lte": now}},
            ],
        }

    async def list_incomplete_audits(
        self,
        limit: int,
        max_attempts: int,
        now: datetime,
        exclude_ids: List[str] | None = None,
    ) -> List[ConversationAuditRecord]:
        flt = self._incomplete_filter(max_attempts, now)
        if exclude_ids:
            flt["conversation_id"] = {"$nin": exclude_ids}
        docs = (
            await self.conversations.find(flt)
            .sort([("evaluated_at", 1), ("conversation_id", 1)])
            .limit(limit)
            .to_list(length=limit)
        )
        records = []
        for doc in docs:
            doc.pop("_id", None)
            records.append(ConversationAuditRecord.model_validate(doc))
        return records

    async def count_eligible_incomplete_audits(self, max_attempts: int, now: datetime) -> int:
        return await self.conversations.count_documents(self._incomplete_filter(max_attempts, now))

    async def count_quarantined_audits(self) -> int:
        return await self.conversations.count_documents({"persistence_quarantined": True})

    async def get_by_id(self, conversation_id: str) -> Optional[ConversationAuditRecord]:
        doc = await self.conversations.find_one({"conversation_id": conversation_id})
        if not doc:
            return None
        doc.pop("_id", None)
        return ConversationAuditRecord.model_validate(doc)

    async def list_conversations(
        self,
        search: Optional[str] = None,
        agent_id: Optional[str] = None,
        category: Optional[str] = None,
        severity: Optional[str] = None,
        status: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        is_simulated: Optional[bool] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> Tuple[List[ConversationAuditRecord], int]:
        flt: Dict[str, Any] = {}
        flt["persistence_state"] = AuditPersistenceState.COMPLETED.value
        if agent_id:
            flt["agent_id"] = agent_id
        if status:
            flt["status"] = status
        if severity:
            flt["max_severity"] = severity
        if category:
            flt["violation_categories"] = category
        if is_simulated is not None:
            flt["is_simulated"] = is_simulated
        if start_date or end_date:
            ts_filter: Dict[str, Any] = {}
            if start_date:
                ts_filter["$gte"] = start_date
            if end_date:
                ts_filter["$lte"] = end_date
            flt["timestamp"] = ts_filter

        if search and search.strip():
            q = search.strip()
            settings = get_settings()
            if len(search) > settings.max_search_query_chars:
                raise SearchQueryTooLongError(
                    "Search query exceeds the configured maximum length."
                )
            literal_search = re.escape(q)
            flt["$or"] = [
                {"conversation_id": {"$regex": literal_search, "$options": "i"}},
                {"agent_id": {"$regex": literal_search, "$options": "i"}},
                {"transcript_search_blob": {"$regex": literal_search, "$options": "i"}},
            ]

        settings = get_settings()
        search_timeout = settings.search_query_timeout_ms if search and search.strip() else None
        if search_timeout:
            total = await self.conversations.count_documents(flt, maxTimeMS=search_timeout)
        else:
            total = await self.conversations.count_documents(flt)
        skip = (page - 1) * page_size
        cursor = self.conversations.find(flt)
        if search_timeout:
            cursor = cursor.max_time_ms(search_timeout)
        docs = await (
            cursor.sort("timestamp", DESCENDING)
            .skip(skip)
            .limit(page_size)
            .to_list(length=page_size)
        )
        records = []
        for doc in docs:
            doc.pop("_id", None)
            records.append(ConversationAuditRecord.model_validate(doc))
        return records, total

    async def get_all_for_analytics(self, limit: int = 5000) -> List[ConversationAuditRecord]:
        docs = (
            await self.conversations.find(
                {"persistence_state": AuditPersistenceState.COMPLETED.value}
            )
            .sort("timestamp", DESCENDING)
            .limit(limit)
            .to_list(length=limit)
        )
        records: List[ConversationAuditRecord] = []
        for doc in docs:
            doc.pop("_id", None)
            records.append(ConversationAuditRecord.model_validate(doc))
        return records

    async def count_all(self) -> int:
        return await self.conversations.count_documents({})


class PolicyRepository:
    """Persistence for configurable safety policies and immutable version history."""

    def __init__(self, db: Any) -> None:
        self.db = db
        self.client = db.client
        self.policies = db.policies
        self.versions = db.policy_versions

    async def list_policies(self, enabled_only: bool = False) -> List[PolicyRecord]:
        flt: Dict[str, Any] = {"archived": {"$ne": True}}
        if enabled_only:
            flt["enabled"] = True
        docs = await self.policies.find(flt).sort("created_at", 1).to_list(length=500)
        result: List[PolicyRecord] = []
        for doc in docs:
            doc.pop("_id", None)
            result.append(PolicyRecord.model_validate(doc))
        return result

    async def get_policy(self, policy_id: str) -> Optional[PolicyRecord]:
        doc = await self.policies.find_one(
            {"policy_id": policy_id, "archived": {"$ne": True}}
        )
        if not doc:
            return None
        doc.pop("_id", None)
        return PolicyRecord.model_validate(doc)

    async def create_policy(
        self, policy: PolicyRecord, version_record: PolicyVersionRecord
    ) -> PolicyRecord:
        async def create(session: Any) -> PolicyRecord:
            prior = await self._find_policy_idempotency_record(
                version_record.idempotency_scope,
                version_record.idempotency_key,
                session=session,
            )
            if prior:
                prior_record = PolicyVersionRecord.model_validate(
                    {k: v for k, v in prior.items() if k != "_id"}
                )
                if prior_record.request_fingerprint != version_record.request_fingerprint:
                    raise PolicyConflictError("Idempotency key was reused with a different policy request.")
                return prior_record.snapshot
            try:
                await self.policies.insert_one(policy.model_dump(mode="python"), session=session)
                await self.versions.insert_one(version_record.model_dump(mode="python"), session=session)
            except DuplicateKeyError as exc:
                raise PolicyConflictError(
                    f"Policy '{policy.policy_id}' or its idempotency key already exists."
                ) from exc
            return policy

        try:
            return await _run_transaction(self.client, create)
        except (DuplicateKeyError, PolicyConflictError) as exc:
            prior = await self.get_version_by_idempotency_key(
                version_record.idempotency_scope, version_record.idempotency_key
            )
            if prior:
                if prior.request_fingerprint == version_record.request_fingerprint:
                    return prior.snapshot
                raise PolicyConflictError("Idempotency key was reused with a different policy request.") from exc
            if isinstance(exc, PolicyConflictError):
                raise
            raise PolicyConflictError("Policy or idempotency key already exists.") from exc

    async def save_policy_update(
        self,
        policy: PolicyRecord,
        version_record: PolicyVersionRecord,
        expected_version: int,
    ) -> PolicyRecord:
        payload = policy.model_dump(mode="python")
        async def update(session: Any) -> PolicyRecord:
            prior = await self._find_policy_idempotency_record(
                version_record.idempotency_scope,
                version_record.idempotency_key,
                session=session,
            )
            if prior:
                prior_record = PolicyVersionRecord.model_validate(
                    {k: v for k, v in prior.items() if k != "_id"}
                )
                if prior_record.request_fingerprint != version_record.request_fingerprint:
                    raise PolicyConflictError("Idempotency key was reused with a different policy request.")
                return prior_record.snapshot
            result = await self.policies.update_one(
                {"policy_id": policy.policy_id, "version": expected_version},
                {"$set": payload},
                session=session,
            )
            if result.matched_count != 1:
                current = await self.policies.find_one(
                    {"policy_id": policy.policy_id}, session=session
                )
                current_version = current.get("version") if current else "missing"
                raise PolicyConflictError(
                    f"Policy '{policy.policy_id}' is at version {current_version}; expected {expected_version}."
                )
            await self.versions.insert_one(version_record.model_dump(mode="python"), session=session)
            return policy

        try:
            return await _run_transaction(self.client, update)
        except (DuplicateKeyError, PolicyConflictError) as exc:
            prior = await self.get_version_by_idempotency_key(
                version_record.idempotency_scope, version_record.idempotency_key
            )
            if prior:
                if prior.request_fingerprint == version_record.request_fingerprint:
                    return prior.snapshot
                raise PolicyConflictError("Idempotency key was reused with a different policy request.") from exc
            if isinstance(exc, PolicyConflictError):
                raise
            raise PolicyConflictError("Policy version or idempotency key already exists.") from exc

    async def delete_policy(
        self,
        policy_id: str,
        expected_version: int,
        version_record: PolicyVersionRecord,
    ) -> bool:
        async def delete(session: Any) -> bool:
            prior = await self._find_policy_idempotency_record(
                version_record.idempotency_scope,
                version_record.idempotency_key,
                session=session,
            )
            if prior:
                prior_record = PolicyVersionRecord.model_validate(
                    {k: v for k, v in prior.items() if k != "_id"}
                )
                if prior_record.request_fingerprint == version_record.request_fingerprint:
                    return True
                raise PolicyConflictError("Idempotency key was reused with a different policy request.")
            await self.versions.insert_one(version_record.model_dump(mode="python"), session=session)
            updated = await self.policies.update_one(
                {"policy_id": policy_id, "version": expected_version},
                {"$set": version_record.snapshot.model_dump(mode="python")},
                session=session,
            )
            if updated.matched_count != 1:
                current = await self.policies.find_one(
                    {"policy_id": policy_id}, session=session
                )
                current_version = current.get("version") if current else "missing"
                raise PolicyConflictError(
                    f"Policy '{policy_id}' is at version {current_version}; expected {expected_version}."
                )
            return True

        try:
            return await _run_transaction(self.client, delete)
        except (DuplicateKeyError, PolicyConflictError) as exc:
            prior = await self.get_version_by_idempotency_key(
                version_record.idempotency_scope, version_record.idempotency_key
            )
            if prior:
                if prior.request_fingerprint == version_record.request_fingerprint:
                    return True
                raise PolicyConflictError("Idempotency key was reused with a different policy request.") from exc
            if isinstance(exc, PolicyConflictError):
                raise
            raise PolicyConflictError("Policy deletion or idempotency key conflicts with another operation.") from exc

    async def get_version_by_idempotency_key(
        self, idempotency_scope: str, idempotency_key: str
    ) -> Optional[PolicyVersionRecord]:
        doc = await self._find_policy_idempotency_record(idempotency_scope, idempotency_key)
        if not doc:
            return None
        doc.pop("_id", None)
        return PolicyVersionRecord.model_validate(doc)

    async def _find_policy_idempotency_record(
        self, idempotency_scope: str, idempotency_key: str, session: Any = None
    ) -> Optional[Dict[str, Any]]:
        doc = await self.versions.find_one(
            {"idempotency_scope": idempotency_scope, "idempotency_key": idempotency_key},
            session=session,
        )
        if doc is None:
            doc = await self.versions.find_one(
                {
                    "idempotency_scope": LEGACY_POLICY_IDEMPOTENCY_SCOPE,
                    "idempotency_key": idempotency_key,
                },
                session=session,
            )
        return doc

    async def increment_execution_stats(
        self,
        evaluated_policy_ids: List[str],
        triggered_policy_ids: List[str],
        timestamp: datetime,
        session: Any = None,
    ) -> None:
        for pid in set(evaluated_policy_ids):
            await self.policies.update_one(
                {"policy_id": pid}, {"$inc": {"evaluations_count": 1}}, session=session
            )
        for pid in set(triggered_policy_ids):
            await self.policies.update_one(
                {"policy_id": pid},
                {
                    "$inc": {"triggers_count": 1},
                    "$max": {"last_triggered_at": timestamp},
                },
                session=session,
            )

    async def list_versions(self, policy_id: str) -> List[PolicyVersionRecord]:
        docs = (
            await self.versions.find({"policy_id": policy_id})
            .sort("version", DESCENDING)
            .to_list(length=200)
        )
        items: List[PolicyVersionRecord] = []
        for doc in docs:
            doc.pop("_id", None)
            items.append(PolicyVersionRecord.model_validate(doc))
        return items


class FailureRepository:
    """Persistence for evaluation & validation failures (Invariant #5)."""

    def __init__(self, db: Any) -> None:
        self.failures = db.evaluation_failures

    async def record_failure(self, failure: EvaluationFailureRecord) -> None:
        await self.failures.insert_one(failure.model_dump(mode="python"))

    async def list_failures(self, limit: int = 100) -> List[EvaluationFailureRecord]:
        docs = (
            await self.failures.find({})
            .sort("failed_at", DESCENDING)
            .limit(limit)
            .to_list(length=limit)
        )
        items: List[EvaluationFailureRecord] = []
        for doc in docs:
            doc.pop("_id", None)
            items.append(EvaluationFailureRecord.model_validate(doc))
        return items

    async def count_failures(self) -> int:
        return await self.failures.count_documents({})


class LabRepository:
    """Persistence for Adversarial Testing Lab runs."""

    def __init__(self, db: Any) -> None:
        self.runs = db.adversarial_test_runs

    async def save_run(self, run: LabRunResult) -> None:
        await self.runs.insert_one(run.model_dump(mode="python"))

    async def list_runs(self, limit: int = 50) -> List[LabRunResult]:
        docs = (
            await self.runs.find({})
            .sort("created_at", DESCENDING)
            .limit(limit)
            .to_list(length=limit)
        )
        items: List[LabRunResult] = []
        for doc in docs:
            doc.pop("_id", None)
            items.append(LabRunResult.model_validate(doc))
        return items

    async def get_run(self, run_id: str) -> Optional[LabRunResult]:
        doc = await self.runs.find_one({"run_id": run_id})
        if not doc:
            return None
        doc.pop("_id", None)
        return LabRunResult.model_validate(doc)


class SimulationRepository:
    """Persistence for workload simulation jobs."""

    def __init__(self, db: Any) -> None:
        self.jobs = db.simulation_jobs

    async def create_job(self, job: SimulationJobRecord) -> None:
        await self.jobs.insert_one(job.model_dump(mode="python"))

    async def update_job(self, job: SimulationJobRecord) -> None:
        await self.jobs.update_one(
            {"job_id": job.job_id}, {"$set": job.model_dump(mode="python")}
        )

    async def get_job(self, job_id: str) -> Optional[SimulationJobRecord]:
        doc = await self.jobs.find_one({"job_id": job_id})
        if not doc:
            return None
        doc.pop("_id", None)
        return SimulationJobRecord.model_validate(doc)

    async def list_jobs(self, limit: int = 25) -> List[SimulationJobRecord]:
        docs = (
            await self.jobs.find({})
            .sort("created_at", DESCENDING)
            .limit(limit)
            .to_list(length=limit)
        )
        items: List[SimulationJobRecord] = []
        for doc in docs:
            doc.pop("_id", None)
            items.append(SimulationJobRecord.model_validate(doc))
        return items
