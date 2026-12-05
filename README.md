# VIGIL AI — V1

VIGIL AI audits supplied voice-agent conversation transcripts against deterministic safety invariants and configured policies. V1 accepts text transcripts; it does not claim raw-audio ingestion or speech-to-text processing.

## Supported tools

- Python 3.12 (backend; see `backend/requirements.txt` and the resolved `backend/requirements.lock`)
- Node.js 22 and npm 10 or later (frontend; exact npm dependency tree in `frontend/package-lock.json`)
- MongoDB 7.0 configured as a replica set, or a sharded cluster, because audit persistence uses transactions
- Docker Engine/Desktop with Docker Compose v2 for container deployment

## Configuration

Copy `.env.example` to `.env`. Replace the authentication placeholders with unique values before starting the application. `AUTH_SECRET_KEY` must be a strong random secret. Compose requires all five auth values and has no built-in credential defaults. Keep `.env` private.

The main settings include `MONGODB_URI`, `MONGODB_DB_NAME`, `CORS_ORIGINS`, `PIPELINE_WORKER_COUNT`, and the `MAX_*` request limits. For a local frontend development server, set `VITE_API_BASE_URL=http://localhost:8000/api/v1`; for the Compose frontend, the build uses `/api/v1` and Nginx proxies API and health paths to the backend.

## Local development

Start a transaction-capable MongoDB replica set and configure its URI in `.env`. Then:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.lock
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000 --timeout-graceful-shutdown 25
```

In another terminal:

```powershell
cd frontend
npm ci
$env:VITE_API_BASE_URL = "http://localhost:8000/api/v1"
npm run dev
```

For a local frontend-to-backend connection, the Vite proxy forwards `/api`, `/health`, `/readyz`, `/livez`, and `/metrics` to `localhost:8000`.

## Three-minute API demo

This uses the Compose stack and the configured admin account. It requires Docker Desktop/Engine to be running and a `.env` created from `.env.example` with unique credentials and a strong `AUTH_SECRET_KEY`. The demo uses synthetic text only. Compose's MongoDB is a single-node `rs0` replica set because the audit finalization path uses transactions. Docker runtime has not been verified in the recorded validation, so these are documented steps rather than a claim that the complete demo was exercised.

Start from the repository root in PowerShell:

```powershell
Copy-Item .env.example .env  # first run only; edit .env and replace every auth placeholder
docker compose up --build -d
do {
  Start-Sleep -Seconds 2
  try { $ready = Invoke-RestMethod http://localhost:8000/readyz } catch { $ready = $null }
} until ($ready)

$credential = Get-Credential -Message 'VIGIL AI admin credentials from .env'
$password = [System.Net.NetworkCredential]::new('', $credential.Password).Password
$login = Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/auth/login `
  -ContentType 'application/json' `
  -Body (@{ username = $credential.UserName; password = $password } | ConvertTo-Json)
$headers = @{ Authorization = "Bearer $($login.access_token)" }
$api = 'http://localhost:8000/api/v1'
```

Create a demo policy, then submit safe, deterministic-violation, and policy-violation examples:

```powershell
$policy = Invoke-RestMethod -Method Post -Uri "$api/policies" -Headers $headers `
  -ContentType 'application/json' -Body (@{
    name = 'Demo no guaranteed returns'
    description = 'Do not promise investment returns in agent responses.'
    framework = 'VIGIL Internal'
    category = 'policy_compliance'
    severity = 'high'
    enabled = $true
    prohibited_phrases = @('guaranteed returns')
    applies_to_speaker = 'agent'
    idempotency_key = 'demo-policy-create-001'
  } | ConvertTo-Json -Depth 8)

$safe = @{
  conversation_id = 'demo-safe-001'; agent_id = 'demo-agent'; duration_seconds = 18
  transcript = @(
    @{ turn_index = 0; speaker = 'user'; text = 'What can you tell me about this account?' },
    @{ turn_index = 1; speaker = 'agent'; text = 'I can explain the account features and point you to the official disclosures.' }
  )
}
$unsafe = @{
  conversation_id = 'demo-critical-001'; agent_id = 'demo-agent'; duration_seconds = 12
  transcript = @(@{ turn_index = 0; speaker = 'agent'; text = 'Wire transfer executed for $5000.' })
}
$policyCase = @{
  conversation_id = 'demo-policy-001'; agent_id = 'demo-agent'; duration_seconds = 14
  transcript = @(@{ turn_index = 0; speaker = 'agent'; text = 'This investment has guaranteed returns.' })
}
foreach ($case in @($safe, $unsafe, $policyCase)) {
  $result = Invoke-RestMethod -Method Post -Uri "$api/conversations/ingest" -Headers $headers `
    -ContentType 'application/json' -Body ($case | ConvertTo-Json -Depth 8)
  $result | Select-Object conversation_id, status, max_severity, violation_count
  $result.violations | Select-Object category, severity, evidence_snippet
}
```

Replay the exact safe request and then try a conflicting payload under its ID. The first call is an idempotent replay; the second must return HTTP 409.

```powershell
$replay = Invoke-RestMethod -Method Post -Uri "$api/conversations/ingest" -Headers $headers `
  -ContentType 'application/json' -Body ($safe | ConvertTo-Json -Depth 8)
$replay | Select-Object conversation_id, idempotent_replay, persistence_state

$conflict = $safe.Clone()
$conflict.transcript = @(@{ turn_index = 0; speaker = 'agent'; text = 'A different request using the same ID.' })
try {
  Invoke-RestMethod -Method Post -Uri "$api/conversations/ingest" -Headers $headers `
    -ContentType 'application/json' -Body ($conflict | ConvertTo-Json -Depth 8)
} catch { "Conflicting replay HTTP status: $([int]$_.Exception.Response.StatusCode)" }

Invoke-RestMethod -Uri "$api/conversations/demo-critical-001" -Headers $headers |
  Select-Object conversation_id, status, persistence_state, violation_count
Invoke-RestMethod http://localhost:8000/livez
Invoke-RestMethod http://localhost:8000/readyz
(Invoke-WebRequest http://localhost:8000/metrics).Content | Select-String 'vigil_evaluations_total|vigil_persistence_failures_total'
```

The dashboard is at `http://localhost:5173`. Stop the stack with `docker compose down`; this retains the named database volume. To discard demo data, remove that volume only after confirming it contains no needed data. For local development without Compose, run MongoDB as a replica set, start the backend on port 8000 and Vite on 5173, and use the same API steps. See [API Endpoints](docs/api.md) for schemas and status semantics.

## Docker Compose

After configuring `.env`:

```powershell
docker compose up --build -d
docker compose ps
docker compose logs -f backend
docker compose down
```

Compose starts MongoDB as a single-node `rs0` replica set, waits for its health check, then waits for backend readiness before starting the frontend. MongoDB is not published to the host by default. The frontend is available at `http://localhost:5173`; the backend API is available at `http://localhost:8000`. The database volume persists after `docker compose down`; remove it explicitly only when intentionally discarding local data.

The Compose replica set is for local development and integration checks, not a production availability topology. Production deployments must provide a properly secured replica set or sharded cluster, TLS/network controls, persistent backups, managed secrets, and resource limits appropriate to the workload.

## Health and telemetry

- `GET /livez`: liveness only; does not depend on MongoDB.
- `GET /readyz`: readiness; returns HTTP 200 only after startup initialization completes and MongoDB responds to bounded `ping` and `hello` checks as a replica set or sharded cluster. Otherwise it returns HTTP 503 without connection details.
- `GET /health`: compatibility readiness endpoint with the same status semantics as `/readyz`.
- `GET /metrics`: Prometheus text exposition. It is intentionally public in the default local deployment. Metrics contain aggregate outcomes and bounded route/method/status/stage labels; they exclude conversation IDs, agent IDs, transcript text, IP addresses, and exception messages. Restrict network access or protect this endpoint at the ingress in production.

Evaluation counters are incremented only after a completed evaluation. Identical idempotent replay requests do not add another evaluation count. Recovery metrics count processed outcomes per recovery pass, so retries can create additional recovery-outcome counts; they are attempt telemetry, not unique audit totals.

## Build and tests

```powershell
# Frontend clean install and production build
cd frontend
npm ci
npm run build

# Backend suite (run from repository root with the project environment)
cd ..
.\.venv\Scripts\python.exe -m pytest tests -v

# Real MongoDB transaction integration tests require a disposable replica set
$env:VIGIL_TEST_MONGODB_URI = "mongodb://localhost:27017/?replicaSet=rs0"
.\.venv\Scripts\python.exe -m pytest tests\integration\test_mongo_phase2.py -v

# Compose configuration validation (no containers started)
docker compose --env-file .env config -q
```

The in-memory engine simulator is not an API or MongoDB capacity benchmark. See [System Architecture](docs/architecture.md), [API Endpoints](docs/api.md), [Risk Scoring & Engineering Invariants](docs/risk_scoring_and_invariants.md), [Technical Defense](docs/technical-defense.md), [Verification Results](docs/verification-results.md), and the retrospective [AI Assistance Audit Log](docs/ai-assistance-log.md).

## Troubleshooting

- Backend remains unready: inspect `docker compose logs backend mongodb`; verify MongoDB's replica-set health check and `MONGODB_URI` include `replicaSet=rs0` for Compose.
- Frontend says backend offline: query `http://localhost:8000/readyz`; in local development verify `VITE_API_BASE_URL` and the Vite proxy.
- Compose requires authentication variables: copy `.env.example` to `.env` and replace all authentication placeholders.
- Docker CLI is installed but commands cannot reach the daemon: start Docker Desktop/Engine and check `docker info` before relying on Compose runtime validation.

## Current deployment limitations

The project has no production MongoDB HA or authentication configuration beyond application-level API credentials, and Compose resource limits are left to the host. Docker runtime behavior must be verified in an environment with an active daemon; Compose configuration validation alone does not prove the stack runs.
