"""Canonical request fingerprints for durable idempotency checks."""

import hashlib
import json
from typing import Any


def canonical_fingerprint(value: Any) -> str:
    """Hash a JSON-compatible value with stable key and separator ordering."""
    encoded = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def policy_idempotency_scope(
    operation: str, policy_id: str | None, actor_id: str
) -> str:
    """Namespace a policy mutation key by operation, resource, and actor."""
    return canonical_fingerprint(
        {"operation": operation, "policy_id": policy_id, "actor_id": actor_id}
    )
