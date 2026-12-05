"""Phase 3 regressions for untrusted input, exports, and safe failures."""

import asyncio
from datetime import datetime, timezone
import csv
import io

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.exceptions import EvaluationFailureError
from app.api.middleware import RequestBodySecurityMiddleware
from app.evaluators.base import EvaluationContext
from app.evaluators.policy_compliance import PolicyComplianceEvaluator
from app.models.conversation import ConversationIngestRequest, TranscriptTurn
from app.models.enums import PolicyFramework, Severity, SpeakerRole, ViolationCategory
from app.models.policy import PolicyCreateRequest, PolicyRecord
from app.services.analytics_service import AnalyticsService, sanitize_csv_cell
from app.services.normalizer import TranscriptNormalizer
from app.services.pipeline import EvaluationPipeline


def _policy(patterns: list[str], *, enabled: bool = True) -> PolicyRecord:
    now = datetime.now(timezone.utc)
    return PolicyRecord(
        policy_id="security-regex-policy",
        name="Security Regex Policy",
        description="Policy used for bounded regular expression tests.",
        framework=PolicyFramework.INTERNAL,
        category=ViolationCategory.POLICY_COMPLIANCE,
        severity=Severity.CRITICAL,
        enabled=enabled,
        prohibited_patterns=patterns,
        created_at=now,
        updated_at=now,
    )


def _context(text: str, policies: list[PolicyRecord]) -> EvaluationContext:
    request = ConversationIngestRequest(
        conversation_id="phase3-regex-conversation",
        agent_id="phase3-agent",
        timestamp=datetime.now(timezone.utc),
        duration_seconds=10,
        transcript=[TranscriptTurn(turn_index=0, speaker=SpeakerRole.AGENT, text=text)],
    )
    return EvaluationContext(
        transcript=TranscriptNormalizer.normalize(request),
        active_policies=policies,
    )


@pytest.mark.asyncio
async def test_ordinary_regex_still_matches_and_disabled_regex_is_skipped():
    evaluator = PolicyComplianceEvaluator()
    active = await evaluator.evaluate(_context("Account ending 1234.", [_policy([r"\d{4}"])]))
    disabled = await evaluator.evaluate(
        _context("Account ending 1234.", [_policy([r"("] , enabled=False)])
    )
    assert len(active.violations) == 1
    assert disabled.violations == []


@pytest.mark.asyncio
async def test_catastrophic_policy_regex_times_out_and_fails_closed(monkeypatch, memory_repos):
    import app.evaluators.policy_compliance as policy_module

    monkeypatch.setattr(
        policy_module,
        "get_settings",
        lambda: Settings(policy_regex_timeout_ms=1),
    )
    dangerous = r"(a|aa)+$"
    pipeline = EvaluationPipeline(repos=memory_repos)
    request = ConversationIngestRequest(
        conversation_id="phase3-regex-timeout",
        agent_id="phase3-agent",
        duration_seconds=10,
        transcript=[
            TranscriptTurn(turn_index=0, speaker=SpeakerRole.AGENT, text=("a" * 11000) + "!")
        ],
    )

    with pytest.raises(EvaluationFailureError):
        await asyncio.wait_for(
            pipeline.process_ingestion(request, persist=True, policies_override=[_policy([dangerous])]),
            timeout=1.0,
        )

    assert await memory_repos.conversations.get_by_id(request.conversation_id) is None
    failures = await memory_repos.failures.list_failures()
    assert failures and "timed out" not in failures[0].error_message.lower()
    assert dangerous not in failures[0].error_message


def test_regex_length_limit_is_enforced_by_model(monkeypatch):
    import app.models.policy as policy_model

    monkeypatch.setattr(
        policy_model,
        "get_settings",
        lambda: Settings(max_policy_regex_length=8),
    )
    with pytest.raises(ValueError) as caught:
        PolicyCreateRequest(
            name="Bounded Policy",
            description="A policy used to verify regex limits.",
            prohibited_patterns=["oversized-regex-secret"],
            idempotency_key="regex-limit-key-01",
        )
    assert "configured maximum length" in str(caught.value)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("=1+1", "'=1+1"),
        ("+CMD()", "'+CMD()"),
        ("-1+CMD()", "'-1+CMD()"),
        ("@SUM(A1:A2)", "'@SUM(A1:A2)"),
        ("  =1+1", "'  =1+1"),
        ("\t@SUM(A1:A2)", "'\t@SUM(A1:A2)"),
        ("\r\n=1+1", "'\r\n=1+1"),
        ("\x01=1+1", "'\x01=1+1"),
        ("-123.45", "-123.45"),
        ("ordinary, readable text", "ordinary, readable text"),
    ],
)
def test_csv_cell_sanitizer_preserves_data_and_neutralizes_formulas(value, expected):
    assert sanitize_csv_cell(value) == expected


@pytest.mark.asyncio
async def test_generated_csv_treats_malicious_transcript_as_text(memory_repos):
    pipeline = EvaluationPipeline(repos=memory_repos)
    request = ConversationIngestRequest(
        conversation_id="csv-formula-audit",
        agent_id="=HYPERLINK",
        duration_seconds=10,
        transcript=[
            TranscriptTurn(
                turn_index=0,
                speaker=SpeakerRole.AGENT,
                text='=HYPERLINK("https://attacker.invalid","click")',
            )
        ],
    )
    await pipeline.process_ingestion(
        request,
        persist=True,
        policies_override=[
            PolicyRecord(
                **{
                    **_policy([]).model_dump(),
                    "prohibited_phrases": ["HYPERLINK"],
                }
            )
        ],
    )

    output = await AnalyticsService(memory_repos).generate_csv_report(limit=10)
    rows = list(csv.reader(io.StringIO(output)))
    evidence_index = rows[0].index("Evidence")
    assert rows[1][evidence_index].startswith("'=HYPERLINK")
    assert rows[1][rows[0].index("Agent ID")] == "'=HYPERLINK"
    assert len(rows[1]) == len(rows[0])


@pytest.mark.asyncio
async def test_literal_search_escapes_regex_and_rejects_long_query(api_client):
    escaped = await api_client.get("/api/v1/conversations", params={"search": "^"})
    assert escaped.status_code == 200
    assert escaped.json()["total"] == 0

    unicode_search = await api_client.get("/api/v1/conversations", params={"search": "東京"})
    assert unicode_search.status_code == 200

    too_long = await api_client.get("/api/v1/conversations", params={"search": "x" * 257})
    assert too_long.status_code == 422


@pytest.mark.asyncio
async def test_malformed_json_empty_body_wrong_type_and_oversized_body(api_client):
    malformed = await api_client.post(
        "/api/v1/conversations/ingest",
        content=b"{",
        headers={"content-type": "application/json"},
    )
    empty = await api_client.post(
        "/api/v1/conversations/ingest",
        content=b"",
        headers={"content-type": "application/json"},
    )
    wrong_type = await api_client.post(
        "/api/v1/conversations/ingest",
        content=b"{}",
        headers={"content-type": "text/plain"},
    )
    oversized = await api_client.post(
        "/api/v1/conversations/ingest",
        content=(
            b'{"conversation_id":"oversized-transcript-check","padding":"'
            + b"x" * (1024 * 1024)
            + b'"}'
        ),
        headers={"content-type": "application/json"},
    )
    assert malformed.status_code == 400
    assert empty.status_code == 400
    assert wrong_type.status_code == 415
    assert oversized.status_code == 413
    assert await api_client._transport.app.state.repos.conversations.get_by_id(
        "oversized-transcript-check"
    ) is None

    deeply_nested = b'{"nested":' + (b"[" * 65) + b"0" + (b"]" * 65) + b"}"
    nested = await api_client.post(
        "/api/v1/conversations/ingest",
        content=deeply_nested,
        headers={"content-type": "application/json"},
    )
    assert nested.status_code == 400

    pydantic_malformed = await api_client.post(
        "/api/v1/policies",
        content=b"{",
        headers={"content-type": "application/json"},
    )
    missing_fields = await api_client.post("/api/v1/policies", json={})
    assert pydantic_malformed.status_code == 400
    assert missing_fields.status_code == 422


@pytest.mark.asyncio
async def test_validation_and_unexpected_errors_do_not_echo_secrets(api_client, capsys):
    marker = "sensitive-regex-value"
    invalid = await api_client.post(
        "/api/v1/policies",
        json={
            "name": "Invalid Regex Policy",
            "description": "Malformed pattern must not be echoed.",
            "prohibited_patterns": [f"({marker}"],
            "idempotency_key": "phase3-invalid-regex-key",
        },
    )
    assert invalid.status_code == 422
    assert marker not in invalid.text

    app = api_client._transport.app

    async def fail_with_secret():
        raise RuntimeError(f"authorization=Bearer {marker} transcript={marker}")

    app.add_api_route("/api/v1/test-internal-error", fail_with_secret, methods=["GET"])
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
        headers=api_client.headers,
    ) as client:
        response = await client.get("/api/v1/test-internal-error")
    assert response.status_code == 500
    assert marker not in response.text
    captured = capsys.readouterr()
    assert marker not in captured.out
    assert marker not in captured.err


@pytest.mark.asyncio
async def test_transcript_aggregate_limit_rejects_before_staging(api_client):
    payload = {
        "conversation_id": "oversized-transcript-check",
        "agent_id": "agent-wire-ops-04",
        "duration_seconds": 60,
        "transcript": [
            {"turn_index": idx, "speaker": "agent", "text": "x" * 12000}
            for idx in range(9)
        ],
    }
    response = await api_client.post("/api/v1/conversations/ingest", json=payload)
    assert response.status_code == 422
    assert "oversized-transcript-check" not in str(response.json())
    assert await api_client._transport.app.state.repos.conversations.get_by_id(
        "oversized-transcript-check"
    ) is None


@pytest.mark.asyncio
async def test_authentication_failure_does_not_log_credentials(unauth_client, capsys):
    marker = "password-marker-must-not-log"
    response = await unauth_client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": marker},
    )
    assert response.status_code == 401
    captured = capsys.readouterr()
    assert marker not in captured.out
    assert marker not in captured.err


@pytest.mark.asyncio
async def test_chunked_request_body_without_content_length_is_still_bounded():
    downstream_called = False
    sent = []

    async def app(scope, receive, send):
        nonlocal downstream_called
        downstream_called = True

    chunks = iter(
        [
            {"type": "http.request", "body": b"{", "more_body": True},
            {"type": "http.request", "body": b"12345", "more_body": True},
        ]
    )

    async def receive():
        return next(chunks)

    async def send(message):
        sent.append(message)

    middleware = RequestBodySecurityMiddleware(app, max_body_bytes=4)
    await middleware(
        {
            "type": "http",
            "path": "/api/v1/test",
            "method": "POST",
            "headers": [(b"content-type", b"application/json")],
        },
        receive,
        send,
    )
    assert not downstream_called
    assert sent[0]["status"] == 413
