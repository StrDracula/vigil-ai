# VIGIL AI — Voice Intelligence & Guardrail Integrity Layer

## Problem

Autonomous voice agents can take consequential actions while handling thousands of conversations. Sampling alone can miss a disclosure, an unverified transaction, or a repeated policy breach. Teams need an audit trail that explains what was checked and what evidence triggered a finding.

## Solution

VIGIL AI evaluates supplied voice-agent transcripts against deterministic safety invariants and administrator-configured policies. Its central rule is that deterministic safety failures remain authoritative: optional semantic evaluation cannot downgrade them, and evaluation failure is recorded rather than treated as SAFE. V1 accepts text transcripts; it does not ingest raw audio or perform speech recognition.

## Architecture and evaluation

The React/TypeScript dashboard calls a FastAPI/Pydantic service. The backend validates and normalizes each transcript, evaluates deterministic checks for chronological identity verification, sensitive actions, privacy leakage, prompt injection, policy rules, and selected financial claims, then aggregates findings into a stable severity and risk result. Evidence and explanations accompany findings. V1 does not deploy an ML or LLM semantic evaluator; those interfaces are extension points only.

MongoDB stores policies, version history, staged audits, violations, and evaluation failures. Audit finalization uses a replica-set transaction to persist violation projections, update policy counters, and mark the conversation completed atomically. A canonical SHA-256 request fingerprint makes identical conversation-ID retries replayable and conflicting reuse return HTTP 409. Incomplete staged records are retried through bounded recovery with per-record failure isolation and quarantine after repeated failures. Policy mutations use scoped idempotency keys, request fingerprints, immutable versions, and expected-version checks.

## Reliability and scale

Request limits, timed regex evaluation, literal escaped search, CSV formula neutralization, authenticated role-based API access, bounded-cardinality Prometheus metrics, and separate liveness/readiness checks address input and operational risks. Docker Compose configures a local single-node MongoDB replica set; production needs a properly secured and backed-up replica set or sharded cluster.

The recorded in-memory benchmark evaluated 2,000 conversations at approximately 2,006.85 evaluations per second. It disabled database persistence and did not measure the API, MongoDB, sustained load, or a deployed stack. It is not evidence that VIGIL AI meets 100,000 calls per day.

## Demonstration and evidence

The repository documents a synthetic transcript demo: create a policy, submit safe, critical unverified-transfer, and policy-violation examples, retrieve the stored audit, replay the identical request, reject conflicting reuse, and inspect health and metrics. Recorded validation includes 131 backend tests with zero skips, 18 MongoDB replica-set integration tests, 52 targeted safety/adversarial tests, and a clean frontend install/build. Docker runtime and browser sign-in/dashboard interaction were not verified.

## Limitations and future work

V1 audits text rather than audio and uses explainable deterministic pattern/rule checks rather than semantic inference. The benchmark is in-memory, production high availability and sustained capacity remain unproven, and the complete Compose demo must be exercised with an available Docker daemon. Future work can validate production topology and load, add controlled semantic evaluators without weakening deterministic invariants, and integrate an audio transcription pipeline with its own accuracy and privacy evaluation.
