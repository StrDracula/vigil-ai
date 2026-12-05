# VIGIL AI — AI Assistance Audit Log

## Scope and evidence basis

This is a retrospective summary based on the available VIGIL AI project handoff and conversation history. Exact historical prompts, raw model outputs, and every intermediate patch are not available as repository artifacts, so this is not a complete prompt-by-prompt record. The project history confirms use of OpenAI Codex/AI assistance for engineering review, remediation planning, implementation, test design, and documentation across the project phases.

## Confirmed assistance areas

- Reviewed safety evaluation, authentication, persistence, policy versioning, regex controls, CSV handling, request limits, metrics, health checks, and deployment configuration.
- Assisted with implementation and regression-test work for chronological invariants, transaction-backed persistence, fingerprint-based idempotency, recovery, security controls, operational checks, and frontend authentication.
- Assisted with Phase 5 validation planning and interpretation. The final recorded validation figures are documented in `docs/verification-results.md` and are not represented as Phase 6 reruns.
- Prepared explanatory documentation and a reproducible demo recipe during Phase 6.

## A flawed assumption identified and corrected

The Phase 2.1 handoff documented an AI-assisted regression-test assumption that any repeated `conversation_id` was a legitimate retry. The test `test_retry_after_success_does_not_duplicate_records_or_counters` replayed a different transcript and expected the original audit result. That expectation was unsafe because it did not distinguish retries from conflicting requests. The defect was corrected by fingerprinting the canonical request, returning HTTP 409 for different content, and changing the test to use an identical payload for successful replay. The available history confirms the issue and correction; the original generation prompt/output is not retained here.

## Review and accountability

AI-generated code, test oracles, and explanations were treated as proposals and checked against implementation and independent review findings. The recorded test suite and MongoDB integration evidence provide validation, but do not establish production readiness, audio capability, or 100,000-calls/day capacity. Operators remain responsible for deployment configuration, credentials, data retention, and production monitoring.
