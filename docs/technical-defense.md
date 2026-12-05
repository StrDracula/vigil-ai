# VIGIL AI — Technical Defense Notes

These answers describe the checked-in V1, not planned capabilities. Paths are repository-relative.

## 1. Why is VIGIL AI needed?

**Answer:** Voice agents can perform consequential actions at volumes where manual review is incomplete. VIGIL creates a repeatable, evidence-bearing audit of supplied transcripts, including whether safety steps happened in the required order.

**Files:** `backend/app/services/pipeline.py`, `backend/app/evaluators/`, `backend/app/database/repositories.py`.

**Follow-up:** Does this guarantee every real-world failure is detected?

**Response:** No. It checks defined transcript-visible rules. Audio transcription errors, implicit meaning, and unmodeled behavior remain outside the guarantee.

## 2. Why are deterministic invariants authoritative?

**Answer:** A must-pass safety condition needs a stable, auditable outcome. The aggregator preserves critical findings, while evaluator failures are separately recorded and cannot become a successful SAFE audit.

**Files:** `backend/app/evaluators/safety_invariant.py`, `backend/app/services/risk_aggregator.py`, `backend/app/services/pipeline.py`.

**Follow-up:** Could an LLM overrule a critical finding?

**Response:** V1 does not run an LLM evaluator. Its extension interfaces do not change deterministic aggregation; any future semantic component must remain secondary.

## 3. How is chronological verification enforced?

**Answer:** The safety evaluator extracts verification and sensitive-action events, orders them by turn and character offset, and requires successful verification to precede the action. Ambiguous timing is treated as a critical finding.

**Files:** `backend/app/evaluators/safety_invariant.py`.

**Follow-up:** What if the transcript only has turn indices?

**Response:** The evaluator uses turn ordering and within-turn character positions. Timestamp ambiguity checks add a failure when supplied offsets are contradictory or non-monotonic.

## 4. How is one verification prevented from authorizing multiple actions?

**Answer:** Successful verification events add consumable tokens. Each executed or authorized sensitive action consumes one; a later action without another preceding verification is a violation.

**Files:** `backend/app/evaluators/safety_invariant.py`.

**Follow-up:** Does proposing an action consume a token?

**Response:** No. A proposal is distinguished from execution or authorization; the rule applies to consequential action events.

## 5. How are policies configured and versioned?

**Answer:** Admin-only policy endpoints validate rules and write the current policy plus an immutable version in one MongoDB transaction. Updates use expected-version compare-and-swap, and deletion archives the policy.

**Files:** `backend/app/api/routes_policies.py`, `backend/app/services/policy_service.py`, `backend/app/database/repositories.py`, `backend/app/database/mongo.py`.

**Follow-up:** What if two admins edit version 4 concurrently?

**Response:** Both cannot successfully advance the same expected version. The stale compare-and-swap returns a conflict, and its transaction does not append a misleading version.

## 6. How is regex exhaustion bounded?

**Answer:** The pinned `regex` engine executes policy patterns with a per-match timeout and a shared per-evaluation budget. Pattern and rule-list sizes are capped. A timeout or invalid enabled legacy pattern fails evaluation rather than being skipped.

**Files:** `backend/requirements.lock`, `backend/app/models/policy.py`, `backend/app/evaluators/policy_compliance.py`, `backend/app/core/config.py`.

**Follow-up:** Is catastrophic backtracking impossible?

**Response:** No. The timeout bounds a match, but behavior depends on the regex engine and process scheduling. Failures are fail-closed and recorded.

## 7. How does semantic evaluation interact with deterministic checks?

**Answer:** V1 has abstract ML/LLM evaluator interfaces but does not execute a semantic model. Deterministic checks and risk aggregation determine the current result.

**Files:** `backend/app/evaluators/base.py`, `backend/app/evaluators/registry.py`, `backend/app/services/risk_aggregator.py`.

**Follow-up:** Why mention semantic evaluation?

**Response:** The interfaces mark a possible future extension point; they are not evidence of deployed semantic capability.

## 8. What happens when evaluation fails?

**Answer:** The pipeline records a categorized evaluation failure and takes an error path; it does not persist a completed SAFE audit for an incomplete evaluation.

**Files:** `backend/app/services/pipeline.py`, `backend/app/models/failure.py`, `backend/app/core/safe_errors.py`.

**Follow-up:** Is the failure itself an audit record?

**Response:** It is separately tracked in `evaluation_failures`; it is not represented as a completed conversation audit.

## 9. How do authentication and RBAC work?

**Answer:** Passwords are verified with PBKDF2-HMAC-SHA256; signed HMAC bearer tokens carry the authenticated username and role. Admin dependencies protect ingestion and sensitive operations; selected policy reads allow authenticated viewers.

**Files:** `backend/app/core/auth.py`, `backend/app/api/deps.py`, `backend/app/api/routes_auth.py`, `backend/app/api/routes_conversations.py`, `backend/app/api/routes_policies.py`.

**Follow-up:** Where do credentials come from?

**Response:** Environment configuration (`AUTH_*` variables). `.env.example` has placeholders; operators must replace them and keep `.env` private.

## 10. How do request fingerprints and idempotency work?

**Answer:** Canonical JSON with sorted keys and compact separators is SHA-256 fingerprinted. Identical content under a conversation ID replays or resumes; different content returns HTTP 409. Policy mutation fingerprints also cover the scoped operation and payload.

**Files:** `backend/app/core/fingerprints.py`, `backend/app/services/pipeline.py`, `backend/app/services/policy_service.py`, `backend/app/database/mongo.py`.

**Follow-up:** Does a conversation replay increment counters again?

**Response:** No. Completed audits replay the stored result; counter increments occur in transaction finalization and are not repeated for a completed record.

## 11. Why are MongoDB replica-set transactions required?

**Answer:** Conversation completion, violation projections, and policy counter increments must commit together. MongoDB transactions require a replica set or sharded cluster; standalone MongoDB is rejected for this persistence path.

**Files:** `backend/app/database/mongo.py`, `backend/app/database/repositories.py`, `docker-compose.yml`.

**Follow-up:** Is the Compose topology production HA?

**Response:** No. Compose configures a single-node replica set to enable transactions locally, not to provide high availability.

## 12. How are incomplete audits recovered?

**Answer:** Staged records keep the evaluated result and required side-effect data. Bounded recovery batches retry eligible records, isolate failures, schedule backoff, and quarantine records after the configured attempt limit.

**Files:** `backend/app/database/repositories.py`, `backend/app/main.py`, `backend/app/core/config.py`.

**Follow-up:** Can one corrupt record stop a recovery pass?

**Response:** Recovery catches and records failures per record so later records can proceed; quarantined records require operational review.

## 13. How is concurrency handled?

**Answer:** A unique conversation ID index arbitrates duplicate staging; fingerprints distinguish matching and conflicting requests. Transactional conditional writes serialize finalization, while unique violation identifiers and transactional counter increments prevent repeated side effects.

**Files:** `backend/app/database/mongo.py`, `backend/app/database/repositories.py`, `backend/app/services/pipeline.py`.

**Follow-up:** Is there a distributed lease?

**Response:** No lease is used for this same-record path. MongoDB write conflicts, conditional state changes, and transaction retries provide serialization; replica-set integration tests exercise the behavior.

## 14. How do metrics avoid unbounded cardinality?

**Answer:** Labels use fixed outcomes, status classes, operations, and route groups. User identifiers, conversation IDs, transcript text, IPs, policy names, and exception messages are excluded.

**Files:** `backend/app/monitoring/metrics.py`, `backend/app/api/middleware.py`, `docs/api.md`.

**Follow-up:** Is `/metrics` authenticated?

**Response:** It is intentionally public in the local deployment. Production ingress should restrict it to trusted scrapers and operators.

## 15. How do liveness and readiness differ?

**Answer:** `/livez` tests whether the process can respond and is independent of MongoDB. `/readyz` and `/health` require successful startup initialization and a bounded database/topology check.

**Files:** `backend/app/api/routes_health.py`, `backend/app/main.py`, `tests/integration/test_phase4_health.py`.

**Follow-up:** Why not make liveness fail during a database outage?

**Response:** That could trigger restart loops when the service process itself is healthy. Readiness removes it from serving while liveness remains available.

## 16. How might the system scale toward 100,000 calls/day?

**Answer:** The daily average is about 1.16 calls per second, but peak and burst load matter more. Production scaling needs measured API/database load, queue and backpressure validation, and a highly available MongoDB topology.

**Files:** `backend/app/services/pipeline.py`, `backend/app/database/repositories.py`, `backend/app/core/config.py`, `docker-compose.yml`.

**Follow-up:** Has 100,000/day capacity been proven?

**Response:** No. The recorded benchmark is in-memory and is not representative of API, MongoDB, sustained, or production capacity.

## 17. What does the current benchmark prove?

**Answer:** The recorded simulator run processed 2,000 generated conversations in memory at approximately 2,006.85 evaluations per second, with reported evaluator latency percentiles. Persistence was disabled.

**Files:** `simulator/run_simulation.py`, `docs/verification-results.md`.

**Follow-up:** Can we multiply that rate by 86,400 to claim daily capacity?

**Response:** No. That ignores API overhead, database transactions, concurrency shape, sustained resource behavior, and production topology.

## 18. What does V1 not implement?

**Answer:** It does not ingest raw audio, perform speech recognition, execute an ML/LLM semantic evaluator, or have verified production high availability. Docker runtime and browser sign-in/dashboard validation are also outstanding in the recorded evidence.

**Files:** `README.md`, `docs/architecture.md`, `docs/verification-results.md`.

**Follow-up:** Could these capabilities be added later?

**Response:** Yes, with separate privacy, accuracy, safety, deployment, and load validation. Additions must not weaken deterministic invariant authority.
