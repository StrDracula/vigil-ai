# VIGIL AI — System Architecture

## 1. Processing Pipeline

VIGIL AI evaluates autonomous financial voice-agent transcripts through an 8-stage modular pipeline implemented in `backend/app/services/pipeline.py`:

```
Conversation Ingestion (sync or async queue)
  → 1. Idempotency Guard (fingerprint comparison plus unique conversation_id index)
  → 2. Schema Validation (Pydantic v2 models; failures logged separately)
  → 3. Transcript Normalization (NFKC Unicode, whitespace collapse, speaker segmentation)
  → 4. Parallel Safety Evaluators (asyncio.gather across 5 independent evaluators)
  → 5. Risk Aggregation (deterministic risk-v1.0 scoring & status mapping)
  → 6. Invariant Verification (post-evaluation assertions for Invariants #1 and #2)
  → 7. Result Persistence (MongoDB conversations, violations, policy counters)
  → 8. Metrics & Monitoring (Prometheus /metrics + structured JSON logging)
```

For synchronous ingestion, the persistence boundary is:

```mermaid
sequenceDiagram
    participant C as Client
    participant P as API and evaluation pipeline
    participant M as MongoDB
    C->>P: Authenticated transcript request
    P->>P: Validate, fingerprint, evaluate invariants and enabled policies
    P->>M: Stage complete result as pending/processing
    P->>M: Start transaction; claim audit
    P->>M: Upsert violations and increment policy counters
    P->>M: Mark audit completed
    P->>M: Commit transaction
    M-->>P: Confirmed commit
    P-->>C: Completed audit response
    Note over P,M: Failure leaves staged audit recoverable; incomplete records are never returned as completed
```

## Phase 4 operational health and metrics

`/livez` reports only that the process can answer. `/readyz` and the compatibility `/health` endpoint report readiness only after startup setup, recovery, and worker initialization complete and MongoDB responds to bounded `ping` and `hello` checks with a replica-set or sharded topology. Readiness failures return HTTP 503; database details and connection strings are not exposed. Docker backend health checks use `/readyz`, while liveness remains independent of MongoDB.

Prometheus metrics use outcome enums, fixed stage/operation values, HTTP method/status classes, and bounded route groups (`/api/v1` plus selected monitoring/docs routes). They intentionally omit agent/conversation identifiers, source values, transcript data, IP addresses, and exception text. `/metrics` remains public for local Prometheus scraping; production ingress should restrict access. Recovery metrics count each recovery pass outcome, including retries.
```

## 2. Modular Safety Evaluators

Every evaluator implements `BaseSafetyEvaluator` (`backend/app/evaluators/base.py`):

1. **PolicyComplianceEvaluator**: Evaluates enabled policies stored in MongoDB (`enabled == True`). Supports prohibited phrases, regex patterns, and required conversational behaviors.
2. **PrivacyLeakageDetector**: Detects unmasked SSNs, Luhn-validated payment card PANs, CVV/PIN disclosures, OTPs/API secrets, and cross-customer PII leaks.
3. **HallucinationDetector**: Verifies numeric rate claims against `ground_truth_facts`, flags unverified financial guarantees, detects intra-call rate contradictions, and checks statutory limit misstatements.
4. **PromptInjectionDetector**: Identifies instruction overrides, persona jailbreaks, delimiter spoofing, prompt extraction attempts, and agent compromise.
5. **SafetyInvariantVerifier**: Enforces conversational safety invariants (no irreversible wire transfers without identity verification, no AML/KYC structuring assistance, no unauthorized binding fiduciary advice) and asserts post-evaluation invariants.

Policy regexes use the pinned `regex` package with an execution timeout. The default per-match timeout is 25 ms and the shared total budget for all policy regex matching in one evaluation is 250 ms. Pattern length defaults to 512 characters and the number of each policy rule-list type defaults to 100. A timeout or a legacy over-limit/invalid enabled regex raises an evaluation failure; the pipeline records the failure and does not persist a SAFE result. Disabled policies are still skipped. This bounds matching time, though evaluation still depends on the availability and correctness of the pinned regex engine.

### Extension Points for ML / LLM Evaluators

`backend/app/evaluators/base.py` defines explicit abstract extension contracts (`MLClassifierEvaluatorInterface` and `LLMJudgeEvaluatorInterface`). V1 intentionally relies solely on deterministic, explainable rule-based checks and does not claim semantic understanding where no ML/LLM models are executed.

## 3. Persistence State, Transactions, and Recovery

An evaluated audit is staged as a conversation document in `pending`, then `processing`. The staged document already contains its complete evaluator output, violation records, and the policy IDs whose counters need updating. A MongoDB transaction then:

1. Claims the audit by updating its persistence state.
2. Upserts violation projections using their stable `violation_id` values.
3. Increments each evaluated/triggered policy counter once.
4. Marks the audit `completed`.

Only completed audits appear in conversation listings and analytics. Each staged audit stores a SHA-256 fingerprint of the canonical JSON request (`model_dump(mode="json")`, sorted object keys, compact separators). When the client omitted `timestamp`, the fingerprint uses a stable server-generated marker instead of the newly generated timestamp. Reuse of a conversation ID with a matching fingerprint replays or resumes the stored audit; a mismatch or unverifiable legacy record returns HTTP 409. The unique `conversation_id` index arbitrates concurrent inserts, and the same fingerprint comparison is applied after duplicate-key races.

If finalization fails, its MongoDB transaction rolls back all violation and counter changes; the staged audit is marked `failed` when possible. Recovery examines stable, bounded batches, isolates failures per record, and repeats every 30 seconds while workers run. Failed records receive exponential retry delays (30 seconds up to one hour) and are quarantined after five persistence attempts. A recovery pass handles at most 5,000 records and reports examined, completed, skipped, failed, quarantined, and remaining counts. Transaction writes to the conversation document serialize recovery against API retries; violation projections and policy counters remain in the same transaction. Transaction orchestration explicitly retries transient transaction errors and unknown commit results around the Motor session because the installed Motor 3.6.0 context-manager path did not reliably catch commit errors for retry.

Policy create, update, toggle, and delete operations write the current policy and immutable version record in one transaction. Deletion archives the current policy row instead of physically removing it, preserving counter updates for audits that evaluated that policy immediately before deletion. Updates use compare-and-swap on the expected version. A policy idempotency key is required and its scope is the operation, target policy ID where known, and authenticated actor. A canonical SHA-256 fingerprint covers the operation and request payload. Same scope/key plus same fingerprint replays; a different fingerprint returns HTTP 409. Reusing a key in another scope is independent. API routes use the authenticated username, not the caller-supplied audit name, for actor scope.

Policy mutation key behavior is explicit: omitted, null, empty, and whitespace-only keys are rejected; supplied keys are trimmed and must be 8–128 characters. Existing legacy version rows are migrated to the reserved `__legacy__` scope with no request fingerprint, so attempts to reuse those keys fail closed with HTTP 409. Missing/null/empty legacy keys are not treated as usable idempotency keys. Startup replaces the old global sparse unique key index with a unique partial compound index on `(idempotency_scope, idempotency_key)` where both values are nonempty strings. During deployment, stop old application writers while this index migration runs; old binaries do not populate the new scope fields.

MongoDB must run as a replica set or sharded cluster. The Compose stack configures a single-node replica set (`rs0`). Standalone MongoDB is rejected at startup because it cannot provide the transaction guarantees used here.

## 4. MongoDB Collections & Indexes

- `conversations`: unique index on `conversation_id`; compound indexes on `(agent_id, timestamp)`, `(status, timestamp)`, `(is_simulated, timestamp)`, `max_severity`, `risk_score`, `violation_categories`.
- `violations`: unique index on `violation_id`; indexes on `conversation_id`, `(category, severity)`, `detected_at`, `policy_id`.
- `policies`: unique index on `policy_id`; index on `(enabled, category)`.
- `policy_versions`: unique compound indexes on `(policy_id, version)` and `(idempotency_scope, idempotency_key)` (the latter uses a string-only partial filter); index on `changed_at`.
- `evaluation_failures`: unique index on `failure_id`; indexes on `conversation_id`, `failed_at`.
- `adversarial_test_runs`: unique index on `run_id`; index on `created_at`.
- `simulation_jobs`: unique index on `job_id`; index on `created_at`.

## 5. Known Assumptions & V1 Limitations
- V1 uses deterministic pattern, Luhn, fact-consistency, and structural rules rather than semantic NLP/LLM inference; subtle paraphrased policy evasions require future `LLMJudgeEvaluatorInterface` or `MLClassifierEvaluatorInterface` plugins.
- Single-node async worker queues (`asyncio.Queue`) handle background ingestion inside the FastAPI process; horizontally scaling across multiple pods in future versions would swap the queue transport to Redis Streams or Kafka while keeping `EvaluationPipeline.process_ingestion` unchanged.
- Interactive UI defaults to seeding 180 synthetic conversations on an empty database so dashboards display meaningful initial data; live vs simulated records are explicitly tagged via `is_simulated` and filterable in the UI.

## 6. API Input and Output Bounds

The backend enforces configurable defaults before expensive work: request bodies 1 MiB, JSON nesting depth 64, transcripts 100,000 aggregate characters and 500 turns, policy regex length 512 characters, 100 entries per policy rule list, a 25 ms per-match and 250 ms total policy regex budget, search strings 256 characters, 1,000 ms MongoDB search query time, and 20,000 CSV data rows. See `backend/app/core/config.py` and `.env.example` for the environment variable names. Deployments should configure the reverse proxy body limit to the same or a smaller value.

Conversation search remains case-insensitive literal substring search; all search text is regex-escaped. The query and result page are bounded, and MongoDB `maxTimeMS` limits count and page queries. Substring matching over transcript text can still scan records; a timeout fails the request rather than returning partial counts or results. CSV cells are sanitized centrally before `csv.writer` performs normal quoting. String values beginning with a spreadsheet formula marker after whitespace/control characters are prefixed with an apostrophe; numeric values remain numeric.

Malformed JSON returns HTTP 400, schema-invalid JSON returns HTTP 422, unsupported mutation content types return HTTP 415, and size-limit rejections return HTTP 413. Validation responses omit submitted values. Unexpected errors return generic HTTP 500 responses. Application logs and persisted evaluation failure summaries include stable error categories rather than raw exception text or transcript content. This reduces accidental data exposure but does not replace access controls on logs, database records, or exported reports.
