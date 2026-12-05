# VIGIL AI — API Reference

Base URL: `http://localhost:8000`

## Health & Monitoring
- `GET /livez` — Process liveness; does not depend on MongoDB.
- `GET /readyz` — Readiness; returns HTTP 200 only after initialization and a bounded MongoDB replica-set/sharded topology probe, otherwise HTTP 503.
- `GET /health` — Compatibility alias for `/readyz`.
- `GET /metrics` — Intentionally public Prometheus text exposition for the local deployment. Labels use fixed outcomes and route groups; caller identifiers, transcript content, IP addresses, and exception messages are excluded. Production ingress should restrict access.

Metrics include evaluation totals/outcomes and latency, evaluation and persistence failures, recovery pass outcomes, HTTP request totals/latency, active policies, queue depth, and measured throughput. Recovery outcomes count processing attempts, not unique audits. Exact names are defined in `backend/app/monitoring/metrics.py`.

## Executive Analytics & Agents
- `GET /api/v1/dashboard/overview?is_simulated={true|false}` — Aggregated KPIs, time-series buckets, category distribution, severity breakdown, agent-by-category heatmap, recent flagged incidents, and risk analysis scores.
- `GET /api/v1/agents?agent_id={id}` — Voice agent compliance, critical counts, latency, and chronological risk trend.
- `GET /api/v1/agents/{agent_id}` — Detailed summary for a single voice agent.

## Conversations & Audit Explorer
- `POST /api/v1/conversations/ingest` — Synchronous schema validation + idempotent evaluation + persistence.
- `POST /api/v1/conversations/ingest/async` — Enqueue conversation for background worker evaluation.
- `POST /api/v1/conversations/ingest/batch` — Evaluate up to 5,000 conversations in a batch.
- `GET /api/v1/conversations` — Search & filter (`search`, `agent_id`, `category`, `severity`, `status`, `start_date`, `end_date`, `is_simulated`, `page`, `page_size`).
- `GET /api/v1/conversations/{conversation_id}` — Complete transcript, violations, evidence snippets, and deterministic risk breakdown.
- `GET /api/v1/failures` — List tracked schema validation & evaluation pipeline failures.

## Policy Management
- `GET /api/v1/policies` — List all policies with execution telemetry.
- `POST /api/v1/policies` — Create policy + immutable v1 audit record.
- `PUT /api/v1/policies/{policy_id}` — Update policy + append new version record.
- `PATCH /api/v1/policies/{policy_id}/toggle` — Enable/disable policy + append version record.
- `DELETE /api/v1/policies/{policy_id}` — Archive version record and remove policy.
- `GET /api/v1/policies/{policy_id}/versions` — Retrieve immutable version history.

Policy create/update/toggle requests require an `idempotency_key` (8–128 non-whitespace characters); delete requests require it as a query parameter. Missing, null, empty, or whitespace-only keys are rejected with HTTP 422. The key is scoped by operation, target policy where known, and authenticated actor. Reuse the same key and identical request when retrying an uncertain response; the original version result is replayed. Reusing a key in the same scope with a different request returns HTTP 409. Update/toggle requests and delete queries accept `expected_version`; stale versions return HTTP 409.

For `POST /api/v1/conversations/ingest`, reusing a `conversation_id` with an identical canonical request replays the stored audit. Reuse with different request content returns HTTP 409. The fingerprint includes all request fields; when `timestamp` is omitted, its server-generated default is represented by a stable marker so a retry remains identical.

## Input and export limits

API request bodies are limited by `MAX_REQUEST_BODY_BYTES` (default 1 MiB) before JSON parsing. JSON nesting is limited by `MAX_JSON_NESTING` (default 64). Ingestion also limits a transcript to `MAX_TRANSCRIPT_CHARS` (default 100,000 characters) and `MAX_TRANSCRIPT_TURNS` (default 500). Policy rule lists are capped by `MAX_POLICY_RULE_COUNT` (default 100); policy regexes are capped by `MAX_POLICY_REGEX_LENGTH` (default 512 characters).

Policy regexes are matched with a per-match timeout (`POLICY_REGEX_TIMEOUT_MS`, default 25 ms) and a shared total regex budget per evaluation (`POLICY_REGEX_BUDGET_MS`, default 250 ms). A timeout fails the evaluation and is recorded; it does not produce a SAFE result. Disabled policies remain skipped.

Conversation `search` is case-insensitive literal substring search; regex metacharacters are escaped. Its maximum length is `MAX_SEARCH_QUERY_CHARS` (default 256). MongoDB count and page queries use `SEARCH_QUERY_TIMEOUT_MS` (default 1,000 ms); page size remains limited to 200. A timeout is surfaced as a request failure rather than returning partial results. Search across transcript text may still require a scan because substring regex queries cannot use a normal MongoDB index efficiently.

CSV export accepts at most `MAX_CSV_EXPORT_ROWS` (default 20,000) requested conversations and also fails with HTTP 413 if expanded violation rows exceed that limit. Every untrusted cell is neutralized against spreadsheet formula interpretation before CSV quoting.

Malformed JSON returns HTTP 400, valid JSON with invalid fields returns HTTP 422, unsupported API mutation content types return HTTP 415, and oversized bodies/exports return HTTP 413. Unexpected server errors return a generic HTTP 500 response. Configure a reverse proxy's body-size limit to match `MAX_REQUEST_BODY_BYTES`; the application enforces its own limit as well.

## Adversarial Testing Lab
- `GET /api/v1/lab/scenarios` — Retrieve predefined financial adversarial test scenarios.
- `POST /api/v1/lab/run` — Evaluate custom or scenario transcript through the live engine.
- `GET /api/v1/lab/runs` — List past test runs for side-by-side comparison.

## Audit Reports & Simulator
- `GET /api/v1/reports/summary` — Preview matching rows for CSV audit export.
- `GET /api/v1/reports/export` — Stream downloadable CSV audit report from MongoDB records.
- `POST /api/v1/simulator/run` — Start async workload simulation (1 to 100,000 calls).
- `GET /api/v1/simulator/jobs` — Monitor simulation job progress and throughput.
