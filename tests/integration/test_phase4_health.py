import asyncio

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import create_app
from app.database.mongo import MongoManager


def test_transaction_readiness_requires_supported_mongo_topology():
    assert MongoManager._supports_transactions({"setName": "rs0", "maxWireVersion": 27})
    assert MongoManager._supports_transactions({"msg": "isdbgrid", "maxWireVersion": 27})
    assert not MongoManager._supports_transactions({"isWritablePrimary": True, "maxWireVersion": 27})
    assert not MongoManager._supports_transactions({"setName": "rs0", "maxWireVersion": 6})


@pytest.mark.asyncio
async def test_liveness_is_independent_of_database_readiness():
    app = create_app(use_lifespan=False)
    app.state.startup_complete = False
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/livez")).status_code == 200
        readiness = await client.get("/readyz")
    assert readiness.status_code == 503
    assert readiness.json()["initialized"] is False
    assert readiness.json()["database"] == "disconnected"


@pytest.mark.asyncio
async def test_readiness_reports_healthy_only_after_dependency_probe():
    app = create_app(use_lifespan=False)
    app.state.startup_complete = True

    class HealthyMongo:
        async def check_readiness(self):
            return True

    app.state.mongo_manager = HealthyMongo()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        readiness = await client.get("/readyz")
    assert readiness.status_code == 200
    assert readiness.json()["status"] == "healthy"
    assert readiness.json()["database"] == "connected"


@pytest.mark.asyncio
async def test_readiness_times_out_without_exposing_exception_details():
    app = create_app(use_lifespan=False)
    app.state.startup_complete = True

    class SlowMongo:
        async def check_readiness(self):
            await asyncio.sleep(5)
            return True

    app.state.mongo_manager = SlowMongo()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        readiness = await client.get("/health")
    assert readiness.status_code == 503
    assert "exception" not in readiness.text.lower()
    assert "mongo://" not in readiness.text.lower()
