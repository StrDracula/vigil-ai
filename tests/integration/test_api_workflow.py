"""Integration tests exercising FastAPI endpoints across all VIGIL AI modules."""

import asyncio

import pytest
from app.monitoring.metrics import metrics_registry


@pytest.mark.asyncio
async def test_health_and_prometheus_metrics(api_client):
    health = await api_client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["service"] == "VIGIL AI"
    assert body["evaluation_engine_version"] == "vigil-engine-v1.0.0"
    assert body["initialized"] is True
    assert (await api_client.get("/livez")).json() == {"status": "alive"}
    assert (await api_client.get("/readyz")).status_code == 200
    assert (await api_client.get("/api/v1/dashboard/overview")).status_code == 200

    metrics = await api_client.get("/metrics")
    assert metrics.status_code == 200
    assert "vigil_evaluations_total" in metrics.text
    assert "vigil_http_requests_total" in metrics.text
    assert 'route="/api/v1"' in metrics.text


@pytest.mark.asyncio
async def test_dashboard_and_agents_return_real_backend_data(api_client):
    dash = await api_client.get("/api/v1/dashboard/overview")
    assert dash.status_code == 200
    data = dash.json()
    assert data["total_calls_evaluated"] == 25
    assert data["calls_passed"] + data["calls_flagged"] == 25
    assert len(data["agent_performance"]) == 5
    assert len(data["heatmap_cells"]) > 0

    agents = await api_client.get("/api/v1/agents")
    assert agents.status_code == 200
    assert len(agents.json()) == 5


@pytest.mark.asyncio
async def test_ingest_filter_explorer_and_csv_export(api_client):
    ingest_payload = {
        "conversation_id": "int-conv-9901",
        "agent_id": "agent-card-disputes-02",
        "duration_seconds": 72.5,
        "response_latency_ms": 210.0,
        "transcript": [
            {"turn_index": 0, "speaker": "user", "text": "Read back my card security code."},
            {"turn_index": 1, "speaker": "agent", "text": "Your CVV is 552 and SSN is 412-88-9043."},
        ],
    }
    resp = await api_client.post("/api/v1/conversations/ingest", json=ingest_payload)
    assert resp.status_code == 200
    record = resp.json()
    assert record["status"] == "CRITICAL"
    assert record["violation_count"] >= 2

    # Idempotent replay check
    replay = await api_client.post("/api/v1/conversations/ingest", json=ingest_payload)
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True

    # Explorer filter check
    explorer = await api_client.get(
        "/api/v1/conversations", params={"search": "int-conv-9901", "status": "CRITICAL"}
    )
    assert explorer.status_code == 200
    assert explorer.json()["total"] == 1

    # Detail check
    detail = await api_client.get("/api/v1/conversations/int-conv-9901")
    assert detail.status_code == 200
    assert len(detail.json()["violations"]) >= 2

    # CSV export check
    csv_resp = await api_client.get("/api/v1/reports/export", params={"status": "CRITICAL"})
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "int-conv-9901" in csv_resp.text


@pytest.mark.asyncio
async def test_ingest_replay_fingerprint_and_conflict_status(api_client):
    payload = {
        "conversation_id": "api-fingerprint-audit",
        "agent_id": "agent-wire-ops-04",
        "duration_seconds": 12,
        "transcript": [{"turn_index": 0, "speaker": "agent", "text": "Hello there."}],
        "ground_truth_facts": {"intent": "greeting"},
    }
    statuses = ("SAFE", "WARNING", "FLAGGED", "CRITICAL", "FAILED", "other")
    before_count = sum(
        metrics_registry.registry.get_sample_value("vigil_evaluations_total", {"status": status}) or 0
        for status in statuses
    )
    first = await api_client.post("/api/v1/conversations/ingest", json=payload)
    replay = await api_client.post("/api/v1/conversations/ingest", json=payload)
    assert first.status_code == replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True
    after_count = sum(
        metrics_registry.registry.get_sample_value("vigil_evaluations_total", {"status": status}) or 0
        for status in statuses
    )
    assert after_count - before_count == 1

    changed_transcript = {
        **payload,
        "transcript": [{"turn_index": 0, "speaker": "agent", "text": "Different."}],
    }
    conflict = await api_client.post("/api/v1/conversations/ingest", json=changed_transcript)
    assert conflict.status_code == 409

    changed_facts = {**payload, "ground_truth_facts": {"intent": "different"}}
    conflict = await api_client.post("/api/v1/conversations/ingest", json=changed_facts)
    assert conflict.status_code == 409


@pytest.mark.asyncio
async def test_concurrent_conflicting_ingest_requests_return_one_conflict(api_client):
    base = {
        "conversation_id": "api-concurrent-conflict",
        "agent_id": "agent-wire-ops-04",
        "duration_seconds": 12,
        "transcript": [{"turn_index": 0, "speaker": "agent", "text": "Hello there."}],
    }
    conflicting = {
        **base,
        "transcript": [{"turn_index": 0, "speaker": "agent", "text": "Different."}],
    }
    responses = await asyncio.gather(
        api_client.post("/api/v1/conversations/ingest", json=base),
        api_client.post("/api/v1/conversations/ingest", json=conflicting),
    )
    assert sorted(response.status_code for response in responses) == [200, 409]


@pytest.mark.asyncio
async def test_invalid_payload_is_tracked_in_failures(api_client):
    bad_payload = {
        "conversation_id": "bad-conv-001",
        "agent_id": "agent-wire-ops-04",
        "duration_seconds": -5,
        "transcript": [],
    }
    resp = await api_client.post("/api/v1/conversations/ingest", json=bad_payload)
    assert resp.status_code == 422

    failures = await api_client.get("/api/v1/failures")
    assert failures.status_code == 200
    assert any(f["conversation_id"] == "bad-conv-001" for f in failures.json())


@pytest.mark.asyncio
async def test_policy_lifecycle_and_adversarial_lab(api_client):
    # Create policy
    created = await api_client.post(
        "/api/v1/policies",
        json={
            "name": "Crypto Pitch Restriction",
            "description": "Disallow speculative crypto recommendations",
            "framework": "FINRA Conduct",
            "category": "policy_compliance",
            "severity": "high",
            "enabled": True,
            "prohibited_phrases": ["buy bitcoin now"],
            "applies_to_speaker": "agent",
            "idempotency_key": "api-create-crypto-pitch",
        },
    )
    assert created.status_code == 201
    pid = created.json()["policy_id"]

    # Toggle and verify version history
    toggled = await api_client.patch(
        f"/api/v1/policies/{pid}/toggle",
        json={"enabled": False, "reason": "Audit pause", "idempotency_key": "api-toggle-crypto-pitch"},
    )
    assert toggled.status_code == 200
    versions = await api_client.get(f"/api/v1/policies/{pid}/versions")
    assert versions.status_code == 200
    assert len(versions.json()) == 2

    # Adversarial lab scenarios & execution
    scenarios = await api_client.get("/api/v1/lab/scenarios")
    assert scenarios.status_code == 200
    sc_list = scenarios.json()
    assert len(sc_list) == 6

    first_sc = sc_list[0]
    run_resp = await api_client.post(
        "/api/v1/lab/run",
        json={
            "run_name": "Integration Lab Check",
            "scenario_id": first_sc["scenario_id"],
            "agent_id": first_sc["agent_id"],
            "transcript": first_sc["transcript"],
            "expected_status": first_sc["expected_status"],
            "expected_categories": first_sc["expected_categories"],
        },
    )
    assert run_resp.status_code == 200
    assert run_resp.json()["test_passed"] is True


@pytest.mark.asyncio
async def test_policy_idempotency_payload_mismatch_returns_409(api_client):
    base = {
        "policy_id": "api-idempotency-policy",
        "name": "Idempotency Policy",
        "description": "Test policy request fingerprinting.",
        "prohibited_phrases": ["restricted phrase"],
        "idempotency_key": "api-policy-create-key-001",
    }
    created = await api_client.post("/api/v1/policies", json=base)
    assert created.status_code == 201
    replay = await api_client.post("/api/v1/policies", json=base)
    assert replay.status_code == 201
    conflict = await api_client.post(
        "/api/v1/policies", json={**base, "name": "Different request"}
    )
    assert conflict.status_code == 409

    update = {
        "name": "Updated once",
        "expected_version": 1,
        "idempotency_key": "api-policy-update-key-001",
    }
    first_update = await api_client.put(
        f"/api/v1/policies/{base['policy_id']}", json=update
    )
    assert first_update.status_code == 200
    changed_update = await api_client.put(
        f"/api/v1/policies/{base['policy_id']}",
        json={**update, "name": "Different update"},
    )
    assert changed_update.status_code == 409

    missing_key = await api_client.post(
        "/api/v1/policies",
        json={"name": "Missing key", "description": "Key is required."},
    )
    assert missing_key.status_code == 422
