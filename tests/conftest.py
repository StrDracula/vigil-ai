"""Shared pytest fixtures for VIGIL AI unit, invariant, integration, security, and load tests."""

from pathlib import Path
import sys
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.auth import AuthManager, AuthenticatedUser, UserRole
from app.core.config import Settings
from app.database.in_memory import InMemoryDatabase
from app.database.repositories import RepositoryContainer
from app.database.seed import seed_initial_data
from app.main import create_app
from app.services.pipeline import EvaluationPipeline
from app.services.risk_aggregator import RiskAggregator
from app.services.simulator_service import SimulatorService


def _test_settings() -> Settings:
    return Settings(
        app_env="local",
        auth_secret_key="test-secret-key-for-pytest-only",
        auth_admin_username="admin",
        auth_admin_password="test-admin-password",
        auth_viewer_username="viewer",
        auth_viewer_password="test-viewer-password",
    )


@pytest_asyncio.fixture
async def memory_repos():
    """Fresh isolated in-memory repository container per test."""
    db = InMemoryDatabase()
    repos = RepositoryContainer(db)
    return repos


@pytest_asyncio.fixture
async def seeded_repos(memory_repos):
    """Repository container pre-seeded with default policies and 25 conversations."""
    pipeline = EvaluationPipeline(repos=memory_repos, risk_aggregator=RiskAggregator())
    await seed_initial_data(memory_repos, pipeline, conversation_count=25)
    return memory_repos


def _build_test_app(seeded_repos):
    app = create_app(use_lifespan=False)
    pipeline = EvaluationPipeline(repos=seeded_repos, risk_aggregator=RiskAggregator())
    simulator = SimulatorService(repos=seeded_repos, pipeline=pipeline)
    auth_manager = AuthManager(_test_settings())

    class ReadyTestDatabase:
        async def check_readiness(self):
            return True

    app.state.mongo_manager = ReadyTestDatabase()
    app.state.startup_complete = True
    app.state.repos = seeded_repos
    app.state.pipeline = pipeline
    app.state.simulator = simulator
    app.state.auth_manager = auth_manager
    return app, auth_manager


@pytest_asyncio.fixture
async def api_client(seeded_repos):
    """Authenticated admin FastAPI AsyncClient wired to isolated in-memory repositories."""
    app, auth_manager = _build_test_app(seeded_repos)
    admin_token = auth_manager.issue_token(
        AuthenticatedUser(username="admin", role=UserRole.ADMIN)
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://testserver",
        headers={"Authorization": f"Bearer {admin_token}"},
    ) as client:
        yield client


@pytest_asyncio.fixture
async def viewer_client(seeded_repos):
    """Authenticated read-only viewer FastAPI AsyncClient."""
    app, auth_manager = _build_test_app(seeded_repos)
    viewer_token = auth_manager.issue_token(
        AuthenticatedUser(username="viewer", role=UserRole.VIEWER)
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://testserver",
        headers={"Authorization": f"Bearer {viewer_token}"},
    ) as client:
        yield client


@pytest_asyncio.fixture
async def unauth_client(seeded_repos):
    """Unauthenticated FastAPI AsyncClient for security tests."""
    app, _ = _build_test_app(seeded_repos)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
