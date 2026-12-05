"""Lightweight async in-memory Mongo-compatible store for isolated unit & invariant tests."""

from copy import deepcopy
from dataclasses import dataclass
import asyncio
from typing import Any, Dict, List, Optional, Tuple
from pymongo.errors import DuplicateKeyError


@dataclass
class InMemoryUpdateResult:
    matched_count: int
    modified_count: int
    upserted_id: Optional[str] = None


class InMemorySession:
    """Rollback-capable transaction test double; Mongo semantics need integration tests."""

    def __init__(self, database: "InMemoryDatabase") -> None:
        self.database = database

    async def __aenter__(self) -> "InMemorySession":
        return self

    async def __aexit__(self, *_: Any) -> None:
        return None

    async def with_transaction(self, callback: Any, **_: Any) -> Any:
        async with self.database._transaction_lock:
            snapshot = {
                name: deepcopy(getattr(self.database, name)._docs)
                for name in self.database._collection_names
            }
            try:
                return await callback(self)
            except Exception:
                for name, docs in snapshot.items():
                    getattr(self.database, name)._docs = docs
                raise


class InMemoryClient:
    def __init__(self, database: "InMemoryDatabase") -> None:
        self.database = database

    async def start_session(self) -> InMemorySession:
        return InMemorySession(self.database)


def _match_filter(doc: Dict[str, Any], flt: Optional[Dict[str, Any]]) -> bool:
    if not flt:
        return True
    for key, expected in flt.items():
        if key == "$or":
            if not any(_match_filter(doc, sub) for sub in expected):
                return False
            continue
        val = doc.get(key)
        if isinstance(expected, dict):
            for op, target in expected.items():
                if op == "$gte" and (val is None or val < target):
                    return False
                elif op == "$lte" and (val is None or val > target):
                    return False
                elif op == "$gt" and (val is None or val <= target):
                    return False
                elif op == "$lt" and (val is None or val >= target):
                    return False
                elif op == "$in":
                    if isinstance(val, list):
                        if not any(v in target for v in val):
                            return False
                    elif val not in target:
                        return False
                elif op == "$nin" and val in target:
                    return False
                elif op == "$exists" and (key in doc) != bool(target):
                    return False
                elif op == "$ne" and val == target:
                    return False
                elif op == "$regex":
                    import re
                    opts = re.IGNORECASE if expected.get("$options", "") == "i" else 0
                    if not isinstance(val, str) or not re.search(target, val, opts):
                        return False
        else:
            if isinstance(val, list):
                if expected not in val:
                    return False
            elif val != expected:
                return False
    return True


class InMemoryCursor:
    """Async cursor mimicking Motor's find cursor."""

    def __init__(self, docs: List[Dict[str, Any]]) -> None:
        self._docs = docs
        self._sort_spec: List[Tuple[str, int]] = []
        self._skip = 0
        self._limit: Optional[int] = None

    def sort(self, key_or_list: Any, direction: int = 1) -> "InMemoryCursor":
        if isinstance(key_or_list, list):
            self._sort_spec = key_or_list
        else:
            self._sort_spec = [(key_or_list, direction)]
        return self

    def skip(self, count: int) -> "InMemoryCursor":
        self._skip = count
        return self

    def limit(self, count: int) -> "InMemoryCursor":
        self._limit = count
        return self

    def max_time_ms(self, _: int) -> "InMemoryCursor":
        return self

    async def to_list(self, length: Optional[int] = None) -> List[Dict[str, Any]]:
        result = list(self._docs)
        for field, direction in reversed(self._sort_spec):
            result.sort(
                key=lambda d: (d.get(field) is None, d.get(field)),
                reverse=(direction == -1),
            )
        if self._skip:
            result = result[self._skip :]
        cap = self._limit if self._limit is not None else length
        if cap is not None and cap > 0:
            result = result[:cap]
        return [deepcopy(d) for d in result]


class InMemoryCollection:
    """Async collection mimicking Motor collection operations."""

    def __init__(self, unique_fields: Optional[List[str]] = None) -> None:
        self._docs: List[Dict[str, Any]] = []
        self._unique_fields: List[str] = unique_fields or []
        self._compound_unique: List[Tuple[str, ...]] = []

    async def create_index(self, keys: List[Tuple[str, int]], unique: bool = False) -> None:
        if unique:
            if len(keys) == 1:
                field = keys[0][0]
                if field not in self._unique_fields:
                    self._unique_fields.append(field)
            else:
                tpl = tuple(k[0] for k in keys)
                if tpl not in self._compound_unique:
                    self._compound_unique.append(tpl)

    async def find_one(
        self,
        flt: Optional[Dict[str, Any]] = None,
        projection: Optional[Dict[str, int]] = None,
        session: Any = None,
    ) -> Optional[Dict[str, Any]]:
        for doc in self._docs:
            if _match_filter(doc, flt):
                return deepcopy(doc)
        return None

    def find(
        self,
        flt: Optional[Dict[str, Any]] = None,
        projection: Optional[Dict[str, int]] = None,
        **_: Any,
    ) -> InMemoryCursor:
        matched = [deepcopy(d) for d in self._docs if _match_filter(d, flt)]
        return InMemoryCursor(matched)

    async def insert_one(self, document: Dict[str, Any], session: Any = None) -> None:
        for field in self._unique_fields:
            if field in document and any(d.get(field) == document[field] for d in self._docs):
                raise DuplicateKeyError(f"Duplicate key on {field}: {document[field]}")
        for tpl in self._compound_unique:
            if tpl == ("idempotency_scope", "idempotency_key") and (
                not document.get("idempotency_scope") or not document.get("idempotency_key")
            ):
                continue
            if all(k in document and document[k] is not None for k in tpl):
                for d in self._docs:
                    if tpl == ("idempotency_scope", "idempotency_key") and (
                        not d.get("idempotency_scope") or not d.get("idempotency_key")
                    ):
                        continue
                    if all(k in d and d[k] is not None for k in tpl) and all(
                        d.get(k) == document.get(k) for k in tpl
                    ):
                        raise DuplicateKeyError(f"Duplicate compound key on {tpl}")
        self._docs.append(deepcopy(document))

    async def insert_many(self, documents: List[Dict[str, Any]], session: Any = None) -> None:
        for doc in documents:
            await self.insert_one(doc)

    async def update_one(
        self,
        flt: Dict[str, Any],
        update: Dict[str, Any],
        upsert: bool = False,
        session: Any = None,
    ) -> InMemoryUpdateResult:
        for idx, doc in enumerate(self._docs):
            if _match_filter(doc, flt):
                if "$set" in update:
                    doc.update(deepcopy(update["$set"]))
                if "$inc" in update:
                    for k, v in update["$inc"].items():
                        doc[k] = doc.get(k, 0) + v
                if "$max" in update:
                    for k, v in update["$max"].items():
                        if doc.get(k) is None or doc[k] < v:
                            doc[k] = v
                if "$push" in update:
                    for k, v in update["$push"].items():
                        doc.setdefault(k, []).append(deepcopy(v))
                self._docs[idx] = doc
                return InMemoryUpdateResult(matched_count=1, modified_count=1)
        if upsert:
            new_doc = deepcopy(flt)
            if "$set" in update:
                new_doc.update(deepcopy(update["$set"]))
            if "$setOnInsert" in update:
                new_doc.update(deepcopy(update["$setOnInsert"]))
            if "$inc" in update:
                for k, v in update["$inc"].items():
                    new_doc[k] = new_doc.get(k, 0) + v
            await self.insert_one(new_doc)
            return InMemoryUpdateResult(matched_count=0, modified_count=0, upserted_id="upserted")
        return InMemoryUpdateResult(matched_count=0, modified_count=0)

    async def delete_one(self, flt: Dict[str, Any], session: Any = None) -> int:
        for idx, doc in enumerate(self._docs):
            if _match_filter(doc, flt):
                self._docs.pop(idx)
                return 1
        return 0

    async def count_documents(
        self,
        flt: Optional[Dict[str, Any]] = None,
        session: Any = None,
        **_: Any,
    ) -> int:
        return sum(1 for doc in self._docs if _match_filter(doc, flt))


class InMemoryDatabase:
    """In-memory database mirroring Mongo collections used by repositories."""

    def __init__(self) -> None:
        self._transaction_lock = asyncio.Lock()
        self.conversations = InMemoryCollection(["conversation_id"])
        self.violations = InMemoryCollection(["violation_id"])
        self.policies = InMemoryCollection(["policy_id"])
        self.policy_versions = InMemoryCollection()
        self.policy_versions._compound_unique.append(("policy_id", "version"))
        self.policy_versions._compound_unique.append(("idempotency_scope", "idempotency_key"))
        self.evaluation_failures = InMemoryCollection(["failure_id"])
        self.adversarial_test_runs = InMemoryCollection(["run_id"])
        self.simulation_jobs = InMemoryCollection(["job_id"])
        self._collection_names = (
            "conversations",
            "violations",
            "policies",
            "policy_versions",
            "evaluation_failures",
            "adversarial_test_runs",
            "simulation_jobs",
        )
        self.client = InMemoryClient(self)
