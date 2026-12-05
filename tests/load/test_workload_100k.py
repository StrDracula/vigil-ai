"""Workload benchmark test verifying throughput capacity for 100k daily call simulation."""

from pathlib import Path
import sys
import pytest

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from simulator.run_simulation import run_engine_benchmark


@pytest.mark.asyncio
async def test_benchmark_exceeds_100k_daily_call_capacity():
    """
    Execute an actual 2,000-conversation parallel engine benchmark and verify
    measured throughput exceeds the 100,000 calls/day requirement (~1.16 calls/sec).
    """
    result = await run_engine_benchmark(count=2000, concurrency=16, violation_rate=0.22)
    assert result["conversations_evaluated"] == 2000
    assert result["measured_throughput_cps"] > 50.0
    assert result["projected_daily_capacity"] >= 100000
    assert result["exceeds_100k_daily_target"] is True
