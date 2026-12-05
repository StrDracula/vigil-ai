# VIGIL AI — Verification Results

## Evidence status

This records the latest Phase 5.1 closure evidence supplied in project history. These tests were not rerun during Phase 6 documentation finalization. Results below are historical; this file does not imply new execution.

| Area | Recorded result | Scope and qualification |
|---|---:|---|
| Complete backend suite | 131 passed, 0 skipped | Final Phase 5.1 checkout; run against a disposable MongoDB replica set. |
| MongoDB integration suite | 18 passed | Real local MongoDB 8.2.3 replica set (`rs0`, port 27018); transaction/failpoint and concurrency checks. |
| Targeted safety/adversarial suite | 52 passed | Safety invariants, policy/regex behavior, and out-of-sample corpus. |
| Frontend clean install/build | Passed | `npm ci`, then TypeScript/Vite production build. Recorded output: 179.08 kB entry JS and 396.23 kB chart chunk. |
| Compose configuration validation | Passed historically | Configuration parsing only; does not exercise containers. |
| Docker runtime | Not verified | Docker daemon was unavailable during Phase 5.1 closure. |
| Browser sign-in/dashboard | Not verified | No successful real browser workflow was recorded. |
| API/database/full-stack benchmark | Not run | No production-style throughput evidence. |

### Reproduction commands

These are the repository's repeatable command forms. The original shell transcript was not retained in the repository, so they are provided for reproduction rather than asserted as verbatim historical command lines.

```powershell
.\.venv\Scripts\python.exe -m pytest tests -v
$env:VIGIL_TEST_MONGODB_URI = 'mongodb://localhost:27018/?replicaSet=rs0'
.\.venv\Scripts\python.exe -m pytest tests\integration\test_mongo_phase2.py -v
cd frontend
npm ci
npm run build
```

The recorded integration environment was a disposable MongoDB 8.2.3 replica set with failpoints enabled. The 18 integration tests are a subset of the 131-test complete run; the 52 targeted tests also overlap. Do not add these counts together.

## Safety and adversarial verification

The Phase 5.1 closure ran 52 targeted safety/adversarial tests on the final safety changes, including invalid-verification phrase regression, deterministic result precedence, and an independently authored transcript corpus. V1 has no deployed semantic evaluator; semantic override protection is architectural behavior and test coverage, not a model evaluation result. The complete suite ran 131 tests with zero skips. These are historical results, not Phase 6 reruns.

## Frontend evidence

The recorded clean installation and production build succeeded using the committed `frontend/package-lock.json`. Phase 5.1 diagnosed the earlier localhost:5173 HTTP 404 as an invalid Vite invocation: stray positional arguments were parsed as a project root, so the expected development server was not serving the frontend. A correctly launched Vite server returned the app at its configured port. That did not exercise actual sign-in or dashboard interaction in a browser.

## Benchmark evidence

The recorded in-memory simulator run evaluated 2,000 conversations at concurrency 16 and violation rate 0.22 in approximately 0.997 seconds, or 2,006.85 evaluations per second. Reported evaluator latency was average 6.175 ms, p50 6.057 ms, p95 6.985 ms, and p99 8.395 ms. The simulator used `persist=False` and in-memory repositories. This measures evaluator execution under that synthetic setup only. It does not prove 100,000 calls/day capacity and cannot be extrapolated to API, MongoDB transaction, sustained-load, or deployed-stack throughput.

## Phase status

- **Phases 1–2.1:** Accepted remediation history; regression coverage is represented in the later suite evidence above.
- **Phase 3:** Accepted; security and input-hardening regression tests are represented in the complete suite.
- **Phase 4:** Implementation accepted; Compose runtime remains unverified because the Docker daemon was unavailable. Health/metrics behavior has automated test coverage.
- **Phase 5 / 5.1:** Final validation recorded as 131 passed, zero skipped, with 18 replica-set integration tests and 52 targeted safety/adversarial tests. Performance and browser/deployment evidence remain limited as stated.
- **Phase 6:** Documentation finalization only; no new product implementation or performance claim.
