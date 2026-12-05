"""Core 8-Stage Safety Evaluation Pipeline with async worker queue and failure tracking."""

import asyncio
from datetime import datetime, timezone
import time
from typing import Any, Dict, List, Optional
import uuid

from app.core.exceptions import (
    ConversationConflictError,
    DuplicateConversationError,
    EvaluationFailureError,
    InvariantViolationError,
    PipelineValidationError,
)
from app.core.fingerprints import canonical_fingerprint
from app.core.logging import get_logger
from app.core.safe_errors import safe_error_summary
from app.database.repositories import RecoveryResult, RepositoryContainer
from app.evaluators.base import EvaluationContext
from app.evaluators.registry import EvaluatorRegistry
from app.evaluators.safety_invariant import SafetyInvariantVerifier
from app.models.conversation import ConversationAuditRecord, ConversationIngestRequest
from app.models.enums import AuditPersistenceState
from app.models.failure import EvaluationFailureRecord
from app.models.policy import PolicyRecord
from app.models.violation import ViolationRecord
from app.monitoring.metrics import metrics_registry
from app.services.normalizer import TranscriptNormalizer
from app.services.policy_service import PolicyService
from app.services.risk_aggregator import RiskAggregator

logger = get_logger(__name__)


class EvaluationPipeline:
    """
    Executes the modular VIGIL AI safety evaluation workflow:
      1. Conversation Ingestion (+ Idempotency check)
      2. Schema Validation
      3. Transcript Normalization
      4. Parallel Safety Evaluators
      5. Invariant Verification
      6. Risk Aggregation
      7. Result Persistence
      8. Metrics and Monitoring
    """

    def __init__(
        self,
        repos: RepositoryContainer,
        evaluator_registry: Optional[EvaluatorRegistry] = None,
        risk_aggregator: Optional[RiskAggregator] = None,
        evaluation_version: str = "vigil-engine-v1.0.0",
        queue_max_size: int = 10000,
    ) -> None:
        self.repos = repos
        self.registry = evaluator_registry or EvaluatorRegistry()
        self.risk_aggregator = risk_aggregator or RiskAggregator()
        self.evaluation_version = evaluation_version

        self._queue: asyncio.Queue[ConversationIngestRequest] = asyncio.Queue(
            maxsize=queue_max_size
        )
        self._workers: List[asyncio.Task[None]] = []
        self._recovery_task: Optional[asyncio.Task[None]] = None
        self._running = False

    async def start_workers(self, worker_count: int = 4) -> None:
        """Start background async ingestion workers."""
        if self._running:
            return
        self._running = True
        for idx in range(worker_count):
            task = asyncio.create_task(self._worker_loop(idx), name=f"vigil-worker-{idx}")
            self._workers.append(task)
        self._recovery_task = asyncio.create_task(
            self._recovery_loop(), name="vigil-audit-recovery"
        )
        logger.info("pipeline_workers_started", worker_count=worker_count)

    async def stop_workers(self) -> None:
        """Gracefully drain/cancel background workers."""
        self._running = False
        for task in self._workers:
            task.cancel()
        tasks = list(self._workers)
        if self._recovery_task is not None:
            self._recovery_task.cancel()
            tasks.append(self._recovery_task)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._workers.clear()
        self._recovery_task = None
        logger.info("pipeline_workers_stopped")

    async def enqueue_async(self, payload: ConversationIngestRequest) -> Dict[str, Any]:
        """Enqueue a conversation for asynchronous background evaluation."""
        await self._queue.put(payload)
        metrics_registry.pipeline_queue_depth.set(self._queue.qsize())
        return {
            "queued": True,
            "conversation_id": payload.conversation_id,
            "queue_depth": self._queue.qsize(),
        }

    async def _worker_loop(self, worker_id: int) -> None:
        while self._running:
            try:
                payload = await self._queue.get()
            except asyncio.CancelledError:
                break
            try:
                await self.process_ingestion(payload, persist=True)
            except Exception as exc:
                logger.error(
                    "background_worker_failure",
                    worker_id=worker_id,
                    error_type=type(exc).__name__,
                )
            finally:
                self._queue.task_done()
                metrics_registry.pipeline_queue_depth.set(self._queue.qsize())

    async def _recovery_loop(self) -> None:
        while self._running:
            await asyncio.sleep(30)
            try:
                await self.recover_incomplete_audits()
            except Exception as exc:
                logger.error(
                    "incomplete_audit_recovery_pass_failed",
                    error_type=type(exc).__name__,
                )

    async def process_ingestion(
        self,
        payload: ConversationIngestRequest,
        persist: bool = True,
        policies_override: Optional[List[PolicyRecord]] = None,
    ) -> ConversationAuditRecord:
        """
        Run the complete 8-stage pipeline for one conversation.
        Never silently discards failures and never interprets failure as SAFE.
        """
        started = time.perf_counter()
        stage = "ingestion_idempotency"
        request_fingerprint = self._fingerprint_request(payload)

        try:
            # Stage 1: Idempotent ingestion check (Invariant #3)
            if persist:
                existing = await self.repos.conversations.get_by_id(payload.conversation_id)
                if existing is not None:
                    self._assert_same_request(existing, request_fingerprint)
                    if existing.persistence_state != AuditPersistenceState.COMPLETED:
                        existing = await self.repos.finalize_audit_record(payload.conversation_id)
                    return existing.model_copy(update={"idempotent_replay": True})

            # Stage 2 & 3: Schema Validation & Transcript Normalization
            stage = "transcript_normalization"
            normalized = TranscriptNormalizer.normalize(payload)

            # Load active policies (only enabled policies will be evaluated; Invariant #4)
            stage = "policy_loading"
            all_policies = (
                policies_override
                if policies_override is not None
                else await self.repos.policies.list_policies(enabled_only=False)
            )
            enabled_policies = [p for p in all_policies if p.enabled]
            snapshot_hash = PolicyService.compute_policy_snapshot_hash(enabled_policies)

            evaluated_at = datetime.now(timezone.utc)
            context = EvaluationContext(
                transcript=normalized,
                active_policies=enabled_policies,
                evaluated_at=evaluated_at,
                evaluation_version=self.evaluation_version,
            )

            # Stage 4: Parallel Safety Evaluators
            stage = "parallel_evaluators"
            evaluator_results = await self.registry.run_parallel(context)
            violations: List[ViolationRecord] = []
            evaluated_policy_ids: List[str] = []
            triggered_policy_ids: List[str] = []

            for result in evaluator_results:
                violations.extend(result.violations)
                evaluated_policy_ids.extend(result.evaluated_policy_ids)
                triggered_policy_ids.extend(result.triggered_policy_ids)

            # Stage 5 & 6: Risk Aggregation & Invariant Verification
            stage = "risk_aggregation"
            risk_breakdown, status, max_severity = self.risk_aggregator.aggregate(violations)

            stage = "invariant_verification"
            SafetyInvariantVerifier.assert_post_evaluation_invariants(status, violations)

            elapsed_ms = round((time.perf_counter() - started) * 1000.0, 3)
            categories = sorted({v.category for v in violations}, key=lambda c: c.value)

            # Invariant #6: Completed evaluations always have evaluated_at & evaluation_version
            audit_record = ConversationAuditRecord(
                conversation_id=payload.conversation_id,
                agent_id=payload.agent_id,
                timestamp=payload.timestamp,
                duration_seconds=payload.duration_seconds,
                response_latency_ms=payload.response_latency_ms,
                transcript=payload.transcript,
                status=status,
                risk_score=risk_breakdown.total_score,
                risk_breakdown=risk_breakdown,
                max_severity=max_severity,
                violation_count=len(violations),
                violation_categories=categories,
                violations=violations,
                evaluated_at=evaluated_at,
                evaluation_version=self.evaluation_version,
                policy_snapshot_hash=snapshot_hash,
                request_fingerprint=request_fingerprint,
                evaluation_latency_ms=elapsed_ms,
                is_simulated=payload.is_simulated,
                source=payload.source,
                idempotent_replay=False,
                metadata=payload.metadata,
            )

            # Stage 7: Result Persistence
            if persist:
                stage = "result_persistence"
                try:
                    await self.repos.stage_audit_record(
                        audit_record,
                        evaluated_policy_ids=evaluated_policy_ids,
                        triggered_policy_ids=triggered_policy_ids,
                    )
                except DuplicateConversationError:
                    existing = await self.repos.conversations.get_by_id(payload.conversation_id)
                    if existing is not None:
                        self._assert_same_request(existing, request_fingerprint)
                        if existing.persistence_state != AuditPersistenceState.COMPLETED:
                            existing = await self.repos.finalize_audit_record(payload.conversation_id)
                        return existing.model_copy(update={"idempotent_replay": True})
                    raise
                except Exception as exc:
                    await self._mark_persistence_failure(
                        payload.conversation_id, exc, operation="stage", count_attempt=True
                    )
                    raise
                try:
                    audit_record = await self.repos.finalize_audit_record(payload.conversation_id)
                except Exception as exc:
                    await self._mark_persistence_failure(
                        payload.conversation_id, exc, operation="finalize"
                    )
                    raise

            # Stage 8: Metrics and Monitoring
            stage = "metrics_monitoring"
            metrics_registry.record_evaluation(
                status=audit_record.status.value,
                latency_seconds=elapsed_ms / 1000.0,
                violations=violations,
            )

            return audit_record

        except ConversationConflictError:
            raise
        except (PipelineValidationError, InvariantViolationError, EvaluationFailureError) as exc:
            await self._record_failure(
                conversation_id=payload.conversation_id,
                agent_id=payload.agent_id,
                stage=stage,
                exc=exc,
                source=payload.source,
            )
            raise
        except Exception as exc:
            await self._record_failure(
                conversation_id=payload.conversation_id,
                agent_id=payload.agent_id,
                stage=stage,
                exc=exc,
                source=payload.source,
            )
            raise EvaluationFailureError(stage=stage, message=str(exc)) from exc

    @staticmethod
    def _assert_same_request(
        existing: ConversationAuditRecord, request_fingerprint: str
    ) -> None:
        if not existing.request_fingerprint or existing.request_fingerprint != request_fingerprint:
            raise ConversationConflictError(
                f"Conversation ID '{existing.conversation_id}' is already bound to a different or unverifiable request."
            )

    @staticmethod
    def _fingerprint_request(payload: ConversationIngestRequest) -> str:
        canonical_request = payload.model_dump(mode="json")
        if "timestamp" not in payload.model_fields_set:
            canonical_request["timestamp"] = "<server-generated>"
        return canonical_fingerprint(canonical_request)

    async def _mark_persistence_failure(
        self, conversation_id: str, exc: Exception, operation: str, count_attempt: bool = False
    ) -> None:
        metrics_registry.record_persistence_failure(operation)
        try:
            await self.repos.mark_audit_failed(
                conversation_id, safe_error_summary(exc), count_attempt=count_attempt
            )
        except Exception as state_exc:
            metrics_registry.record_persistence_failure("failure_state")
            logger.error(
                "audit_failure_state_update_failed",
                error_type=type(state_exc).__name__,
            )

    async def record_raw_validation_failure(
        self,
        raw_payload: Dict[str, Any],
        source: str = "api_ingest",
    ) -> EvaluationFailureRecord:
        """Persist schema validation failures when payload fails prior to pipeline entry (Invariant #5)."""
        failure = EvaluationFailureRecord(
            failure_id=f"fail-{uuid.uuid4().hex[:12]}",
            conversation_id=str(raw_payload.get("conversation_id"))
            if raw_payload.get("conversation_id")
            else None,
            agent_id=str(raw_payload.get("agent_id")) if raw_payload.get("agent_id") else None,
            stage="schema_validation",
            error_type="PipelineValidationError",
            error_message="Request validation failed; field details withheld.",
            failed_at=datetime.now(timezone.utc),
            source=source,
            payload_summary={"keys": sorted(list(raw_payload.keys()))[:20]},
        )
        await self.repos.failures.record_failure(failure)
        metrics_registry.record_failure("schema_validation")
        logger.warning(
            "schema_validation_failure_tracked",
            failure_id=failure.failure_id,
            error_type="RequestValidationError",
        )
        return failure

    async def _record_failure(
        self,
        conversation_id: Optional[str],
        agent_id: Optional[str],
        stage: str,
        exc: Exception,
        source: str,
    ) -> None:
        failure = EvaluationFailureRecord(
            failure_id=f"fail-{uuid.uuid4().hex[:12]}",
            conversation_id=conversation_id,
            agent_id=agent_id,
            stage=stage,
            error_type=type(exc).__name__,
            error_message=safe_error_summary(exc)[:1000],
            failed_at=datetime.now(timezone.utc),
            source=source,
        )
        await self.repos.failures.record_failure(failure)
        metrics_registry.record_failure(stage)
        logger.error(
            "evaluation_pipeline_failure",
            failure_id=failure.failure_id,
            stage=stage,
            error_type=type(exc).__name__,
        )

    async def recover_incomplete_audits(self) -> RecoveryResult:
        """Resume staged audits left pending by a process interruption."""
        result = await self.repos.recover_incomplete_audits()
        metrics_registry.record_recovery(
            completed=result.records_completed,
            skipped=result.records_skipped,
            failed=result.records_failed,
            deferred=result.records_deferred,
        )
        if result.records_examined or result.records_deferred or result.remaining_eligible:
            logger.info(
                "incomplete_audits_recovery_finished",
                records_examined=result.records_examined,
                records_completed=result.records_completed,
                records_skipped=result.records_skipped,
                records_failed=result.records_failed,
                records_deferred=result.records_deferred,
                remaining_eligible=result.remaining_eligible,
            )
        return result
