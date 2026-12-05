"""Phase 1 security & policy-validation integration tests."""

import pytest
import app.core.auth as auth_module


@pytest.mark.asyncio
async def test_unauthenticated_requests_rejected_401(unauth_client):
    protected_gets = [
        "/api/v1/dashboard/overview",
        "/api/v1/agents",
        "/api/v1/conversations",
        "/api/v1/conversations/any-id",
        "/api/v1/policies",
        "/api/v1/reports/export",
        "/api/v1/failures",
    ]
    for path in protected_gets:
        resp = await unauth_client.get(path)
        assert resp.status_code == 401, f"Expected 401 on {path}, got {resp.status_code}"

    post_resp = await unauth_client.post(
        "/api/v1/policies",
        json={
            "name": "Unauth Policy",
            "description": "Should be rejected",
            "prohibited_phrases": ["test"],
            "idempotency_key": "unauth-create-key-001",
        },
    )
    assert post_resp.status_code == 401


@pytest.mark.asyncio
async def test_login_flow_and_invalid_credentials(unauth_client):
    bad = await unauth_client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "wrong"}
    )
    assert bad.status_code == 401

    ok = await unauth_client.post(
        "/api/v1/auth/login",
        json={"username": "viewer", "password": "test-viewer-password"},
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["role"] == "viewer"
    assert body["access_token"]


@pytest.mark.asyncio
async def test_malformed_tampered_and_expired_bearer_tokens_return_401(api_client, monkeypatch):
    app = api_client._transport.app
    manager = app.state.auth_manager
    user = manager.authenticate("admin", "test-admin-password")
    assert user is not None

    clock = [1000]
    monkeypatch.setattr(auth_module.time, "time", lambda: clock[0])
    valid_token = manager.issue_token(user)
    clock[0] = 40_000
    for token in ("not-a-token", valid_token[:-1] + ("A" if valid_token[-1] != "A" else "B")):
        response = await api_client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 401

    clock[0] = 1000
    expired_token = manager.issue_token(user)
    clock[0] += manager.settings.auth_token_ttl_seconds + 1
    expired = await api_client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_token}"}
    )
    assert expired.status_code == 401


@pytest.mark.asyncio
async def test_viewer_read_only_rbac_enforcement(viewer_client):
    # Allowed aggregate & policy read endpoints
    assert (await viewer_client.get("/api/v1/dashboard/overview")).status_code == 200
    assert (await viewer_client.get("/api/v1/agents")).status_code == 200
    assert (await viewer_client.get("/api/v1/policies")).status_code == 200

    # Forbidden: transcript retrieval, CSV export, policy write/delete, ingestion
    assert (await viewer_client.get("/api/v1/conversations")).status_code == 403
    assert (await viewer_client.get("/api/v1/reports/export")).status_code == 403
    assert (
        await viewer_client.post(
            "/api/v1/policies",
            json={
                "name": "Viewer Attempt",
                "description": "Viewer cannot create policy",
                "prohibited_phrases": ["test"],
                "idempotency_key": "viewer-create-key-001",
            },
        )
    ).status_code == 403
    assert (await viewer_client.delete("/api/v1/policies/pol-pci-pan-masking")).status_code == 403


@pytest.mark.asyncio
async def test_admin_can_access_protected_resources_and_invalid_regex_returns_422(api_client):
    assert (await api_client.get("/api/v1/conversations")).status_code == 200
    assert (await api_client.get("/api/v1/reports/export")).status_code == 200

    bad_policy = await api_client.post(
        "/api/v1/policies",
        json={
            "name": "Invalid Regex Policy",
            "description": "Should return 422",
            "prohibited_patterns": ["(broken[regex"],
            "idempotency_key": "admin-bad-regex-key-001",
        },
    )
    assert bad_policy.status_code == 422
