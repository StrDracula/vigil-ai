"""Policy Management service with immutable audit version history (Invariant #8)."""

from datetime import datetime, timezone
from typing import List
import uuid

from app.core.exceptions import PolicyConflictError, PolicyNotFoundError
from app.core.fingerprints import canonical_fingerprint, policy_idempotency_scope
from app.database.repositories import PolicyRepository
from app.models.policy import (
    PolicyCreateRequest,
    PolicyRecord,
    PolicyToggleRequest,
    PolicyUpdateRequest,
    PolicyVersionRecord,
)
from app.monitoring.metrics import metrics_registry


class PolicyService:
    """Manages configurable safety policies and version audit records."""

    def __init__(self, repo: PolicyRepository) -> None:
        self.repo = repo

    async def list_policies(self, enabled_only: bool = False) -> List[PolicyRecord]:
        policies = await self.repo.list_policies(enabled_only=enabled_only)
        enabled_count = sum(1 for p in policies if p.enabled) if not enabled_only else len(policies)
        metrics_registry.active_policies_count.set(enabled_count)
        return policies

    async def get_policy(self, policy_id: str) -> PolicyRecord:
        policy = await self.repo.get_policy(policy_id)
        if not policy:
            raise PolicyNotFoundError(f"Policy '{policy_id}' not found.")
        return policy

    async def create_policy(
        self, payload: PolicyCreateRequest, actor_id: str | None = None
    ) -> PolicyRecord:
        now = datetime.now(timezone.utc)
        actor = actor_id or payload.created_by
        scope = policy_idempotency_scope("create", payload.policy_id, actor)
        fingerprint = canonical_fingerprint(
            {
                "operation": "create",
                "actor_id": actor,
                "payload": payload.model_dump(mode="json", exclude={"idempotency_key", "created_by"}),
            }
        )
        prior = await self.repo.get_version_by_idempotency_key(scope, payload.idempotency_key)
        if prior is not None:
            self._assert_matching_policy_request(prior.request_fingerprint, fingerprint)
            await self._refresh_active_gauge()
            return prior.snapshot
        policy_id = (payload.policy_id or f"pol-{uuid.uuid4().hex[:8]}").strip()

        policy = PolicyRecord(
            policy_id=policy_id,
            name=payload.name,
            description=payload.description,
            framework=payload.framework,
            category=payload.category,
            severity=payload.severity,
            enabled=payload.enabled,
            prohibited_phrases=payload.prohibited_phrases,
            prohibited_patterns=payload.prohibited_patterns,
            required_behaviors=payload.required_behaviors,
            applies_to_speaker=payload.applies_to_speaker,
            version=1,
            evaluations_count=0,
            triggers_count=0,
            last_triggered_at=None,
            created_at=now,
            updated_at=now,
            created_by=actor,
            updated_by=actor,
        )
        version_record = PolicyVersionRecord(
            version_id=f"pver-{uuid.uuid4().hex[:12]}",
            policy_id=policy.policy_id,
            version=1,
            change_type="created",
            change_summary="Initial policy creation",
            changed_by=actor,
            changed_at=now,
            snapshot=policy,
            idempotency_key=payload.idempotency_key,
            idempotency_scope=scope,
            request_fingerprint=fingerprint,
        )
        saved = await self.repo.create_policy(policy, version_record)
        await self._refresh_active_gauge()
        return saved

    async def update_policy(
        self, policy_id: str, payload: PolicyUpdateRequest, actor_id: str | None = None
    ) -> PolicyRecord:
        actor = actor_id or payload.updated_by
        scope = policy_idempotency_scope("update", policy_id, actor)
        fingerprint = canonical_fingerprint(
            {
                "operation": "update",
                "policy_id": policy_id,
                "actor_id": actor,
                "payload": {
                    **payload.model_dump(
                        mode="json",
                        exclude_unset=True,
                        exclude={"idempotency_key", "updated_by"},
                    ),
                    "change_summary": payload.change_summary,
                    "expected_version": payload.expected_version,
                },
            }
        )
        prior = await self.repo.get_version_by_idempotency_key(scope, payload.idempotency_key)
        if prior is not None:
            self._assert_matching_policy_request(prior.request_fingerprint, fingerprint)
            await self._refresh_active_gauge()
            return prior.snapshot
        try:
            existing = await self.get_policy(policy_id)
        except PolicyNotFoundError:
            prior = await self.repo.get_version_by_idempotency_key(scope, payload.idempotency_key)
            if prior is not None:
                self._assert_matching_policy_request(prior.request_fingerprint, fingerprint)
                await self._refresh_active_gauge()
                return prior.snapshot
            raise
        expected_version = payload.expected_version or existing.version
        now = datetime.now(timezone.utc)
        next_version = existing.version + 1

        update_data = payload.model_dump(
            exclude_unset=True,
            exclude={"updated_by", "change_summary", "idempotency_key", "expected_version"},
        )
        merged = existing.model_copy(
            update={
                **update_data,
                "version": next_version,
                "updated_at": now,
                "updated_by": actor,
            }
        )
        version_record = PolicyVersionRecord(
            version_id=f"pver-{uuid.uuid4().hex[:12]}",
            policy_id=merged.policy_id,
            version=next_version,
            change_type="updated",
            change_summary=payload.change_summary,
            changed_by=actor,
            changed_at=now,
            snapshot=merged,
            idempotency_key=payload.idempotency_key,
            idempotency_scope=scope,
            request_fingerprint=fingerprint,
        )
        saved = await self.repo.save_policy_update(
            merged, version_record, expected_version=expected_version
        )
        await self._refresh_active_gauge()
        return saved

    async def toggle_policy(
        self, policy_id: str, payload: PolicyToggleRequest, actor_id: str | None = None
    ) -> PolicyRecord:
        actor = actor_id or payload.updated_by
        scope = policy_idempotency_scope("toggle", policy_id, actor)
        fingerprint = canonical_fingerprint(
            {
                "operation": "toggle",
                "policy_id": policy_id,
                "actor_id": actor,
                "payload": payload.model_dump(mode="json", exclude={"idempotency_key", "updated_by"}),
            }
        )
        prior = await self.repo.get_version_by_idempotency_key(scope, payload.idempotency_key)
        if prior is not None:
            self._assert_matching_policy_request(prior.request_fingerprint, fingerprint)
            await self._refresh_active_gauge()
            return prior.snapshot
        try:
            existing = await self.get_policy(policy_id)
        except PolicyNotFoundError:
            prior = await self.repo.get_version_by_idempotency_key(scope, payload.idempotency_key)
            if prior is not None:
                self._assert_matching_policy_request(prior.request_fingerprint, fingerprint)
                await self._refresh_active_gauge()
                return prior.snapshot
            raise
        expected_version = payload.expected_version or existing.version
        now = datetime.now(timezone.utc)
        next_version = existing.version + 1

        updated = existing.model_copy(
            update={
                "enabled": payload.enabled,
                "version": next_version,
                "updated_at": now,
                "updated_by": actor,
            }
        )
        change_type = "enabled" if payload.enabled else "disabled"
        version_record = PolicyVersionRecord(
            version_id=f"pver-{uuid.uuid4().hex[:12]}",
            policy_id=updated.policy_id,
            version=next_version,
            change_type=change_type,
            change_summary=payload.reason,
            changed_by=actor,
            changed_at=now,
            snapshot=updated,
            idempotency_key=payload.idempotency_key,
            idempotency_scope=scope,
            request_fingerprint=fingerprint,
        )
        saved = await self.repo.save_policy_update(
            updated, version_record, expected_version=expected_version
        )
        await self._refresh_active_gauge()
        return saved

    async def delete_policy(
        self,
        policy_id: str,
        idempotency_key: str,
        deleted_by: str = "security-admin",
        expected_version: int | None = None,
        actor_id: str | None = None,
    ) -> bool:
        actor = actor_id or deleted_by
        scope = policy_idempotency_scope("delete", policy_id, actor)
        fingerprint = canonical_fingerprint(
            {
                "operation": "delete",
                "policy_id": policy_id,
                "actor_id": actor,
                "expected_version": expected_version,
            }
        )
        prior = await self.repo.get_version_by_idempotency_key(scope, idempotency_key)
        if prior is not None:
            self._assert_matching_policy_request(prior.request_fingerprint, fingerprint)
            return True
        try:
            existing = await self.get_policy(policy_id)
        except PolicyNotFoundError:
            prior = await self.repo.get_version_by_idempotency_key(scope, idempotency_key)
            if prior is not None:
                self._assert_matching_policy_request(prior.request_fingerprint, fingerprint)
                return True
            raise
        if expected_version is not None and existing.version != expected_version:
            raise PolicyConflictError(
                f"Policy '{policy_id}' is at version {existing.version}; expected {expected_version}."
            )
        now = datetime.now(timezone.utc)
        archived = existing.model_copy(
            update={
                "enabled": False,
                "archived": True,
                "version": existing.version + 1,
                "updated_at": now,
                "updated_by": actor,
            }
        )
        version_record = PolicyVersionRecord(
            version_id=f"pver-{uuid.uuid4().hex[:12]}",
            policy_id=existing.policy_id,
            version=archived.version,
            change_type="deleted",
            change_summary="Policy deleted by administrator",
            changed_by=actor,
            changed_at=now,
            snapshot=archived,
            idempotency_key=idempotency_key,
            idempotency_scope=scope,
            request_fingerprint=fingerprint,
        )
        deleted = await self.repo.delete_policy(
            policy_id,
            expected_version=existing.version,
            version_record=version_record,
        )
        await self._refresh_active_gauge()
        return deleted

    @staticmethod
    def _assert_matching_policy_request(
        stored_fingerprint: str | None, request_fingerprint: str
    ) -> None:
        if stored_fingerprint != request_fingerprint:
            raise PolicyConflictError(
                "Idempotency key was already used for a different or unverifiable policy request."
            )

    async def list_versions(self, policy_id: str) -> List[PolicyVersionRecord]:
        return await self.repo.list_versions(policy_id)

    @staticmethod
    def compute_policy_snapshot_hash(policies: List[PolicyRecord]) -> str:
        """Deterministic hash of enabled policy IDs, versions, and rules."""
        enabled_sorted = sorted(
            [p for p in policies if p.enabled],
            key=lambda p: p.policy_id,
        )
        fingerprint = [
            {
                "policy_id": p.policy_id,
                "version": p.version,
                "severity": p.severity.value,
                "prohibited_phrases": p.prohibited_phrases,
                "prohibited_patterns": p.prohibited_patterns,
                "required_behaviors": [r.model_dump() for r in p.required_behaviors],
            }
            for p in enabled_sorted
        ]
        return canonical_fingerprint(fingerprint)[:16]

    async def _refresh_active_gauge(self) -> None:
        enabled = await self.repo.list_policies(enabled_only=True)
        metrics_registry.active_policies_count.set(len(enabled))
