"""
Standalone CLI workload simulator for VIGIL AI.

Supports:
  1. Direct in-process engine benchmarking (e.g., 100,000-conversation daily workload simulation).
  2. Live HTTP API ingestion against a running VIGIL AI backend.

Usage:
  python simulator/run_simulation.py --count 100000 --mode engine
  python simulator/run_simulation.py --count 500 --mode api --api-url http://localhost:8000
"""

import argparse
import asyncio
import json
from pathlib import Path
import random
import sys
import time

# Ensure backend package is importable when invoked from repo root
ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import httpx
from app.database.in_memory import InMemoryDatabase
from app.database.repositories import RepositoryContainer
from app.database.seed import DEFAULT_POLICIES
from app.services.pipeline import EvaluationPipeline
from app.services.policy_service import PolicyService
from app.services.simulator_service import generate_synthetic_conversation


async def run_engine_benchmark(count: int, concurrency: int, violation_rate: float) -> dict:
    """Benchmark the Safety Evaluation Engine across N synthetic conversations."""
    db = InMemoryDatabase()
    repos = RepositoryContainer(db)
    policy_svc = PolicyService(repos.policies)
    for req in DEFAULT_POLICIES:
        await policy_svc.create_policy(req)
    policies = await repos.policies.list_policies(enabled_only=True)

    pipeline = EvaluationPipeline(repos=repos)
    rng = random.Random(100000)

    semaphore = asyncio.Semaphore(concurrency)
    started = time.perf_counter()

    statuses = {"SAFE": 0, "WARNING": 0, "FLAGGED": 0, "CRITICAL": 0}
    total_violations = 0
    latencies = []

    async def _run_one(idx: int) -> None:
        nonlocal total_violations
        async with semaphore:
            payload = generate_synthetic_conversation(
                index=idx,
                rng=rng,
                violation_rate=violation_rate,
                critical_ratio=0.25,
                source="cli_benchmark",
            )
            audit = await pipeline.process_ingestion(
                payload, persist=False, policies_override=policies
            )
            statuses[audit.status.value] = statuses.get(audit.status.value, 0) + 1
            total_violations += audit.violation_count
            latencies.append(audit.evaluation_latency_ms)

    batch_size = 500
    for start in range(0, count, batch_size):
        end = min(start + batch_size, count)
        await asyncio.gather(*[_run_one(i) for i in range(start, end)])

    elapsed = time.perf_counter() - started
    latencies.sort()
    p50 = latencies[int(0.50 * len(latencies))] if latencies else 0.0
    p95 = latencies[int(0.95 * len(latencies))] if latencies else 0.0
    p99 = latencies[int(0.99 * len(latencies))] if latencies else 0.0
    cps = count / max(elapsed, 0.0001)

    return {
        "mode": "engine_in_memory_benchmark",
        "conversations_evaluated": count,
        "concurrency": concurrency,
        "elapsed_seconds": round(elapsed, 3),
        "measured_throughput_cps": round(cps, 2),
        "projected_daily_capacity": int(cps * 86400),
        "exceeds_100k_daily_target": (cps * 86400) >= 100000,
        "latency_ms": {
            "avg": round(sum(latencies) / max(len(latencies), 1), 3),
            "p50": round(p50, 3),
            "p95": round(p95, 3),
            "p99": round(p99, 3),
        },
        "total_violations_detected": total_violations,
        "status_breakdown": statuses,
    }


async def run_api_batch(
    count: int, api_url: str, concurrency: int, violation_rate: float
) -> dict:
    """Send synthetic conversations to a live VIGIL AI backend over HTTP."""
    rng = random.Random(2026)
    semaphore = asyncio.Semaphore(concurrency)
    started = time.perf_counter()
    succeeded = 0
    failed = 0
    statuses: dict[str, int] = {}

    async with httpx.AsyncClient(base_url=api_url.rstrip("/"), timeout=30.0) as client:
        async def _post_one(idx: int) -> None:
            nonlocal succeeded, failed
            async with semaphore:
                payload = generate_synthetic_conversation(
                    index=idx,
                    rng=rng,
                    violation_rate=violation_rate,
                    source="cli_api_simulator",
                )
                resp = await client.post(
                    "/api/v1/conversations/ingest",
                    json=payload.model_dump(mode="json"),
                )
                if resp.status_code == 200:
                    succeeded += 1
                    st = resp.json().get("status", "UNKNOWN")
                    statuses[st] = statuses.get(st, 0) + 1
                else:
                    failed += 1

        await asyncio.gather(*[_post_one(i) for i in range(count)])

    elapsed = time.perf_counter() - started
    return {
        "mode": "live_http_api",
        "api_url": api_url,
        "conversations_sent": count,
        "succeeded": succeeded,
        "failed": failed,
        "elapsed_seconds": round(elapsed, 3),
        "measured_throughput_cps": round(succeeded / max(elapsed, 0.001), 2),
        "status_breakdown": statuses,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="VIGIL AI Synthetic Workload Simulator")
    parser.add_argument("--count", type=int, default=1000, help="Number of conversations to simulate")
    parser.add_argument("--mode", choices=["engine", "api"], default="engine")
    parser.add_argument("--api-url", default="http://localhost:8000")
    parser.add_argument("--concurrency", type=int, default=16)
    parser.add_argument("--violation-rate", type=float, default=0.20)
    args = parser.parse_args()

    if args.mode == "engine":
        result = asyncio.run(
            run_engine_benchmark(args.count, args.concurrency, args.violation_rate)
        )
    else:
        result = asyncio.run(
            run_api_batch(args.count, args.api_url, args.concurrency, args.violation_rate)
        )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
