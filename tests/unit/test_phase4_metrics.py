from app.monitoring.metrics import MetricsRegistry
from app.core.exceptions import EvaluationFailureError
from app.models.conversation import ConversationIngestRequest
from app.services.pipeline import EvaluationPipeline
from app.monitoring.metrics import metrics_registry
import pytest


def test_metrics_dimensions_are_bounded_and_exclude_caller_values():
    registry = MetricsRegistry()
    registry.record_evaluation(
        status="SAFE",
        latency_seconds=0.01,
        violations=[],
    )
    registry.record_evaluation(
        status="attacker-controlled-status",
        latency_seconds=0.02,
        violations=[],
    )
    registry.record_failure("attacker-controlled-stage")
    registry.record_persistence_failure("attacker-controlled-operation")
    registry.record_recovery(completed=2, skipped=1, failed=3, deferred=4)
    registry.record_http_request("PURGE", "/attacker/path", 418, 0.001)

    output = registry.export_prometheus().decode()
    assert 'vigil_evaluations_total{status="SAFE"} 1.0' in output
    assert 'vigil_evaluations_total{status="other"} 1.0' in output
    assert 'vigil_evaluation_failures_total{stage="other"} 1.0' in output
    assert 'vigil_persistence_failures_total{operation="other"} 1.0' in output
    assert 'vigil_recovery_outcomes_total{outcome="completed"} 2.0' in output
    assert 'vigil_http_requests_total{method="OTHER",route="other",status_class="4xx"} 1.0' in output
    assert "attacker-controlled" not in output


def test_http_metrics_use_route_groups_and_status_classes():
    registry = MetricsRegistry()
    registry.record_http_request("GET", "/api/v1/conversations/{conversation_id}", 200, 0.1)
    output = registry.export_prometheus().decode()
    assert 'route="/api/v1"' in output
    assert 'method="GET"' in output
    assert 'status_class="2xx"' in output
    assert "conversation_id}" not in output


@pytest.mark.asyncio
async def test_pipeline_persistence_failure_is_counted(memory_repos):
    async def fail_stage(*args, **kwargs):
        raise OSError("database unavailable")

    memory_repos.stage_audit_record = fail_stage
    pipeline = EvaluationPipeline(repos=memory_repos)
    request = ConversationIngestRequest(
        conversation_id="phase4-persist-failure",
        agent_id="agent-01",
        duration_seconds=1,
        transcript=[{"turn_index": 0, "speaker": "agent", "text": "Hello."}],
    )
    before = metrics_registry.registry.get_sample_value(
        "vigil_persistence_failures_total", {"operation": "stage"}
    ) or 0

    with pytest.raises(EvaluationFailureError):
        await pipeline.process_ingestion(request, policies_override=[])

    after = metrics_registry.registry.get_sample_value(
        "vigil_persistence_failures_total", {"operation": "stage"}
    ) or 0
    assert after - before == 1
