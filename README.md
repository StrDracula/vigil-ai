# VIGIL AI
### Voice Intelligence & Guardrail Integrity Layer

**Continuous safety auditing. Deterministic verification. Accountable autonomous agents.**

VIGIL AI is a safety auditing and compliance monitoring platform designed for autonomous voice agents operating in high-stakes environments.

As voice agents increasingly handle financial conversations, customer interactions, and sensitive operations, ensuring that every interaction follows safety requirements becomes essential. VIGIL AI provides an independent evaluation layer that analyzes agent conversations, identifies policy violations, verifies critical safety invariants, calculates risk, and maintains an auditable record of every evaluation.

Rather than relying on a single opaque AI judgment, VIGIL AI places **deterministic safety verification at the center of its evaluation architecture**. Every finding is supported by identifiable rules, evidence, and risk classifications.

It combines a modular evaluation engine, configurable compliance policies, transactional audit persistence, an analytics dashboard, and operational monitoring into one integrated platform.

---

## Overview

VIGIL AI is designed to answer four critical questions:

- **Did the agent follow the required policies?**
- **Did the agent perform or authorize an unsafe action?**
- **How severe is the detected violation?**
- **Can the evaluation be reliably stored, retrieved, and audited?**

The platform processes conversation transcripts through independent safety evaluators, aggregates their findings, verifies system invariants, and persists the completed audit.

The result is a centralized environment for monitoring agent behavior, investigating incidents, managing compliance policies, and analyzing operational risk.

## Core Capabilities

### 1. Deterministic Safety Evaluation

A modular evaluation engine analyzes conversations using five independent evaluators:

| Evaluator | Responsibility |
|---|---|
| Policy Compliance | Detects prohibited phrases, configured regex patterns, and missing required conversational behaviors |
| Privacy Leakage | Identifies exposed sensitive information, payment-card data, authentication secrets, and cross-customer PII leakage |
| Hallucination Detection | Checks financial claims against reference facts and identifies unsupported guarantees, contradictory rates, and incorrect statutory information |
| Prompt Injection Detection | Detects instruction overrides, jailbreak attempts, prompt extraction, and attempts to compromise agent behavior |
| Safety Invariant Verification | Enforces critical operational constraints, including identity verification before sensitive actions and restrictions on unsafe financial assistance |

Each evaluator contributes structured findings to the overall assessment.

### 2. Safety Invariants and Risk Assessment

VIGIL AI enforces safety requirements that must remain true regardless of the outcome of other evaluators.

Examples include:

- Sensitive financial actions must not be executed before successful identity verification.
- Verification evidence must precede the action it authorizes.
- A verification event cannot authorize multiple independent sensitive actions.
- Unsafe AML/KYC assistance must be identified.
- Unauthorized binding fiduciary advice must be flagged.

The evaluation engine considers event order rather than simply checking whether a verification statement exists somewhere in the conversation.

Findings are aggregated into a deterministic risk score, severity classification, and audit status.

**A critical safety failure cannot be cleared by a lower-risk result from another evaluator.** Evaluation failures also do not silently become SAFE outcomes.

### 3. Configurable Compliance Policies

Organizations can define and manage policies without modifying the evaluation engine.

Policy management supports:

- Prohibited phrases.
- Regular-expression rules.
- Required conversational behaviors.
- Policy categories and severity levels.
- Speaker-specific policy application.
- Enable/disable controls.
- Immutable policy version history.
- Policy execution telemetry.

Policy mutations use idempotency controls and version checks to prevent conflicting updates and ambiguous retries.

Regex evaluation is protected by configurable pattern limits, execution timeouts, and shared evaluation budgets.

### 4. Conversation Auditing and Investigation

The platform provides centralized conversation ingestion and audit retrieval.

Capabilities include:

- Synchronous conversation evaluation.
- Asynchronous background ingestion.
- Batch ingestion of up to 5,000 conversations per request.
- Conversation search and filtering.
- Agent-level compliance summaries.
- Violation evidence snippets.
- Severity and category classification.
- Evaluation failure tracking.
- Historical audit retrieval.

Every completed audit retains its evaluation results and associated violation records.

### 5. Transactional Audit Persistence

Reliable audit records are essential in compliance-oriented systems.

VIGIL AI uses MongoDB transactions to finalize conversation audits and their associated violations.

The persistence workflow includes:

1. Stage the evaluated conversation.
2. Claim the audit for finalization.
3. Upsert violation records.
4. Update associated policy counters.
5. Mark the audit as completed.
6. Commit the transaction.

If finalization fails, the transaction prevents partially committed violation and policy-counter updates.

Additional reliability mechanisms include:

- Canonical SHA-256 request fingerprints.
- Idempotent conversation ingestion.
- Unique database indexes.
- Transaction retry handling.
- Concurrent finalization protection.
- Background recovery of incomplete audits.
- Exponential retry delays.
- Quarantine of repeatedly failing records.

Submitting the same conversation ID with identical content replays the existing audit. Reusing that ID with different content returns HTTP 409.

### 6. Analytics and Operational Visibility

VIGIL AI includes a centralized dashboard for understanding agent behavior and compliance trends.

The analytics layer provides:

- Overall compliance and risk KPIs.
- Conversation and violation trends.
- Severity distribution.
- Violation category breakdown.
- Agent-by-category risk heatmaps.
- Recent flagged incidents.
- Individual agent performance summaries.
- Risk trend analysis.
- Simulated versus evaluated conversation filtering.

The platform also exposes Prometheus-compatible operational metrics for evaluation outcomes, latency, persistence failures, recovery activity, HTTP requests, and system workload.

### 7. Adversarial Testing and Workload Simulation

The integrated testing environment allows safety behavior to be evaluated against predefined and custom scenarios.

It supports:

- Financial adversarial scenarios.
- Custom transcript evaluation.
- Historical test-run retrieval.
- Side-by-side scenario comparison.
- Workload simulation.
- Simulation job progress and throughput monitoring.

The workload simulator supports configurable jobs of up to 100,000 calls. This is a simulation input limit, not a claim of verified production throughput.

---

## System Architecture

VIGIL AI follows a modular, deterministic-first processing architecture.

```mermaid
flowchart TD
    A[Conversation Transcript] --> B[FastAPI Ingestion Layer]
    B --> C[Idempotency Guard]
    C --> D[Schema Validation]
    D --> E[Transcript Normalization]

    E --> F1[Policy Compliance]
    E --> F2[Privacy Leakage]
    E --> F3[Hallucination Detection]
    E --> F4[Prompt Injection Detection]
    E --> F5[Safety Invariant Verification]

    F1 --> G[Risk Aggregation]
    F2 --> G
    F3 --> G
    F4 --> G
    F5 --> G

    G --> H[Post-Evaluation Invariant Checks]
    H --> I[Transactional Audit Persistence]
    I --> J[(MongoDB)]

    J --> K[Analytics Dashboard]
    J --> L[Audit Explorer]
    J --> M[Reports and Exports]

    B --> N[Prometheus Metrics]
    I --> N
```

### Processing Pipeline

Every conversation passes through an eight-stage processing pipeline:

| Stage | Operation |
|---|---|
| 1 | Idempotency guard and request fingerprint validation |
| 2 | Schema validation |
| 3 | Transcript normalization |
| 4 | Parallel execution of safety evaluators |
| 5 | Deterministic risk aggregation |
| 6 | Post-evaluation invariant verification |
| 7 | Transactional result persistence |
| 8 | Metrics and structured monitoring |

The architecture separates evaluation, risk aggregation, persistence, and monitoring so that each responsibility can be tested and maintained independently.

For additional implementation details, see [System Architecture](docs/architecture.md).

---

## Technology Stack

| Layer | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite |
| UI and Styling | Tailwind CSS, Lucide |
| Data Visualization | Recharts |
| Backend | Python 3.12, FastAPI |
| API Validation | Pydantic |
| Database | MongoDB 7.0+ |
| Authentication | Password hashing, signed bearer tokens, role-based access control |
| Monitoring | Prometheus-compatible metrics |
| Containerization | Docker, Docker Compose |
| Testing | Pytest, adversarial test corpus, MongoDB replica-set integration tests |

---

## Getting Started

### Prerequisites

Install the following:

- Python 3.12
- Node.js 22
- npm 10 or later
- MongoDB 7.0 configured as a replica set, or a sharded cluster
- Docker Engine or Docker Desktop with Docker Compose v2 (for container deployment)

MongoDB must support transactions. A standalone MongoDB instance is not sufficient.

### 1. Clone the repository

```bash
git clone https://github.com/StrDracula/vigil-ai.git
cd vigil-ai
```

### 2. Configure environment variables

Copy the example environment file:

**Windows PowerShell**

```powershell
Copy-Item .env.example .env
```

**Linux/macOS**

```bash
cp .env.example .env
```

Edit `.env` and configure:

- `AUTH_SECRET_KEY`
- `AUTH_ADMIN_USERNAME`
- `AUTH_ADMIN_PASSWORD`
- `AUTH_VIEWER_USERNAME`
- `AUTH_VIEWER_PASSWORD`

Use unique credentials and a strong randomly generated secret key.

Never commit `.env` or real credentials to source control.

### 3. Start the application with Docker Compose

Ensure Docker Desktop or Docker Engine is running, then execute:

```bash
docker compose up --build -d
```

Check container status:

```bash
docker compose ps
```

View application logs:

```bash
docker compose logs -f backend
```

### 4. Access the application

| Component | Address |
|---|---|
| Frontend Dashboard | http://localhost:5173 |
| Backend API | http://localhost:8000 |
| API Documentation | http://localhost:8000/docs |
| Liveness | http://localhost:8000/livez |
| Readiness | http://localhost:8000/readyz |
| Prometheus Metrics | http://localhost:8000/metrics |

The Compose configuration starts MongoDB as a single-node replica set, followed by the backend and frontend after their respective health checks succeed.

The database uses a persistent Docker volume.

To stop the application:

```bash
docker compose down
```

To remove the database volume as well, use:

```bash
docker compose down -v
```

**Warning:** The second command permanently removes the Compose database volume and its stored data.

---

## Local Development

For development without Docker, configure a transaction-capable MongoDB replica set and set the corresponding connection details in `.env`.

### Backend

From the repository root:

```powershell
py -3.12 -m venv .venv

.\.venv\Scripts\python.exe -m pip install -r backend\requirements.lock

.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000 --timeout-graceful-shutdown 25
```

### Frontend

Open a second terminal:

```powershell
cd frontend

npm ci

$env:VITE_API_BASE_URL = "http://localhost:8000/api/v1"

npm run dev
```

The frontend development server uses the configured Vite proxy for API and health endpoints.

---

## API Reference

Base URL:

```text
http://localhost:8000
```

### Health and Monitoring

| Method | Endpoint | Description |
|---|---|---|
| GET | `/livez` | Process liveness |
| GET | `/readyz` | Application and database readiness |
| GET | `/health` | Readiness compatibility endpoint |
| GET | `/metrics` | Prometheus metrics |

### Conversation Auditing

| Method | Endpoint | Description |
|---|---|---|
| POST | `/api/v1/conversations/ingest` | Synchronous conversation evaluation |
| POST | `/api/v1/conversations/ingest/async` | Asynchronous ingestion |
| POST | `/api/v1/conversations/ingest/batch` | Batch ingestion |
| GET | `/api/v1/conversations` | Search and filter audits |
| GET | `/api/v1/conversations/{conversation_id}` | Retrieve complete audit details |
| GET | `/api/v1/failures` | Retrieve tracked evaluation failures |

### Policy Management

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/v1/policies` | List policies |
| POST | `/api/v1/policies` | Create a policy |
| PUT | `/api/v1/policies/{policy_id}` | Update a policy |
| PATCH | `/api/v1/policies/{policy_id}/toggle` | Enable or disable a policy |
| DELETE | `/api/v1/policies/{policy_id}` | Archive and remove a policy |
| GET | `/api/v1/policies/{policy_id}/versions` | Retrieve policy version history |

### Analytics and Simulation

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/v1/dashboard/overview` | Dashboard analytics |
| GET | `/api/v1/agents` | Agent compliance summaries |
| GET | `/api/v1/agents/{agent_id}` | Individual agent details |
| GET | `/api/v1/lab/scenarios` | Adversarial test scenarios |
| POST | `/api/v1/lab/run` | Execute an adversarial test |
| GET | `/api/v1/lab/runs` | Retrieve previous test runs |
| GET | `/api/v1/reports/summary` | Audit export preview |
| GET | `/api/v1/reports/export` | Download CSV audit reports |
| POST | `/api/v1/simulator/run` | Start a workload simulation |
| GET | `/api/v1/simulator/jobs` | Monitor simulation jobs |

For complete request schemas, validation rules, response semantics, and configuration limits, see [API Reference](docs/api.md).

---

## Security and Reliability

VIGIL AI incorporates multiple defensive mechanisms throughout its evaluation and persistence layers.

**Authentication and authorization**
- Password hashing using PBKDF2-HMAC-SHA256.
- Signed bearer-token authentication.
- Admin and viewer roles.
- Protected application endpoints.

**Input and execution controls**
- Request body size limits.
- JSON nesting limits.
- Transcript character and turn limits.
- Policy rule count and regex length limits.
- Per-pattern regex execution timeouts.
- Shared regex evaluation budgets.
- Bounded database query execution.
- Safe handling of malformed requests.

**Audit integrity**
- Canonical SHA-256 request fingerprints.
- Idempotent ingestion.
- Transactional audit finalization.
- Unique database constraints.
- Policy version history.
- Recovery of incomplete persistence operations.

**Data protection**
- CSV formula-injection protection.
- Redacted application error responses.
- Structured failure reporting.
- Bounded Prometheus metric labels.
- Exclusion of transcript content and caller identifiers from metric labels.

Production deployments should additionally enforce TLS, network restrictions, managed secret storage, database authentication, backup policies, and appropriate access controls for logs, reports, and monitoring endpoints.

---

## Testing and Verification

VIGIL AI includes automated testing across safety evaluation, policy behavior, security controls, API functionality, persistence, and adversarial scenarios.

Recorded verification evidence:

| Verification Area | Result |
|---|---|
| Complete backend test suite | 131 passed, 0 skipped |
| MongoDB transaction integration tests | 18 passed |
| Targeted safety and adversarial tests | 52 passed |
| Frontend clean installation and production build | Passed |
| Compose configuration validation | Passed |

The MongoDB integration tests exercised a disposable replica set and transaction-related failure scenarios. The integration and targeted test counts overlap with the complete backend suite; they are not additional independent test totals.

**Performance measurement**

A recorded in-memory evaluator benchmark processed 2,000 synthetic conversations at concurrency 16:

| Metric | Recorded Result |
|---|---:|
| Evaluations per second | 2,006.85 |
| Average evaluator latency | 6.175 ms |
| p50 latency | 6.057 ms |
| p95 latency | 6.985 ms |
| p99 latency | 8.395 ms |

This benchmark used in-memory repositories with persistence disabled. It measures evaluator execution under that synthetic configuration, not end-to-end API, MongoDB, sustained-load, or production throughput.

The recorded test results are documented in [Verification Results](docs/verification-results.md).

---

## Architecture and Engineering Documentation

The repository includes detailed technical documentation:

| Document | Description |
|---|---|
| [System Architecture](docs/architecture.md) | Processing pipeline, evaluators, persistence, and recovery |
| [API Reference](docs/api.md) | API endpoints, schemas, and operational behavior |
| [Risk Scoring and Invariants](docs/risk_scoring_and_invariants.md) | Risk aggregation and safety guarantees |
| [Technical Defense](docs/technical-defense.md) | Implementation decisions and engineering explanations |
| [Verification Results](docs/verification-results.md) | Automated test and benchmark evidence |
| [AI Assistance Audit Log](docs/ai-assistance-log.md) | Retrospective record of AI-assisted development |

---

## Project Structure

```text
vigil-ai/
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── core/
│   │   ├── evaluators/
│   │   ├── models/
│   │   ├── repositories/
│   │   ├── services/
│   │   └── monitoring/
│   ├── requirements.lock
│   └── requirements.txt
│
├── frontend/
│   ├── src/
│   ├── public/
│   ├── Dockerfile
│   └── package-lock.json
│
├── simulator/
│
├── tests/
│   ├── integration/
│   ├── adversarial/
│   └── unit and API tests
│
├── docs/
│   ├── architecture.md
│   ├── api.md
│   ├── risk_scoring_and_invariants.md
│   ├── technical-defense.md
│   ├── verification-results.md
│   └── ai-assistance-log.md
│
├── Dockerfile
├── docker-compose.yml
├── .env.example
├── .gitignore
├── pytest.ini
├── SUBMISSION.md
└── README.md
```

---

## Scope and Operational Considerations

VIGIL AI is designed as an independent auditing layer for autonomous voice-agent systems.

Its current ingestion interface evaluates **text-based conversation transcripts**. Raw audio ingestion and speech-to-text transcription are not implemented as part of the platform. An upstream voice system or transcription service must provide the transcript.

The current safety engine uses deterministic pattern-based, structural, and fact-consistency evaluation. It does not execute an ML classifier or LLM judge in the deployed evaluation pipeline. Extension interfaces are defined for future ML and LLM-based evaluators, while deterministic safety checks remain authoritative.

The included Docker Compose configuration is intended for local deployment and evaluation. Its single-node MongoDB replica set provides transaction support but does not provide production high availability.

Production deployment requires infrastructure validation, appropriate MongoDB topology, secured ingress, managed credentials, resource limits, backups, and end-to-end load testing.

These boundaries are documented explicitly so that evaluation results and deployment claims remain technically verifiable.

---

## Design Philosophy

VIGIL AI is built around five engineering principles:

1. **Safety before probability** — critical deterministic invariants must not be overridden by less certain evaluations.
2. **Explainability over opacity** — violations should have identifiable rules, severity, and supporting evidence.
3. **Integrity over convenience** — audit records must remain consistent across retries, concurrency, and persistence failures.
4. **Fail closed** — inability to evaluate must never be silently interpreted as a safe conversation.
5. **Observability by design** — system behavior, failures, and operational health should be measurable without exposing sensitive conversation data.

---

## License

No open-source license has been specified for this repository. All rights remain with the respective copyright holder unless a license is added.

---

<p align="center">
  <strong>VIGIL AI</strong><br/>
  Making autonomous conversations accountable.
</p>
