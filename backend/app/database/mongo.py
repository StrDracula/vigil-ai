"""MongoDB connection management and index initialization."""

import asyncio
from typing import Optional
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo import ASCENDING, DESCENDING

from app.core.logging import get_logger

logger = get_logger(__name__)


class MongoManager:
    """Manages async Motor client lifecycle and MongoDB schema indexes."""

    def __init__(self, uri: str, db_name: str) -> None:
        self.uri = uri
        self.db_name = db_name
        self.client: Optional[AsyncIOMotorClient] = None
        self.db: Optional[AsyncIOMotorDatabase] = None

    async def connect(self) -> AsyncIOMotorDatabase:
        """Connect to MongoDB and ensure required indexes exist."""
        self.client = AsyncIOMotorClient(
            self.uri,
            serverSelectionTimeoutMS=2000,
            connectTimeoutMS=2000,
            socketTimeoutMS=2000,
            tz_aware=True,
        )
        self.db = self.client[self.db_name]
        await self.client.admin.command("ping")
        topology = await self.client.admin.command("hello")
        if not self._supports_transactions(topology):
            await self.disconnect()
            raise RuntimeError(
                "VIGIL persistence requires transaction-capable MongoDB replica-set or sharded-cluster topology."
            )
        await self.ensure_indexes()
        logger.info("mongodb_connected", db_name=self.db_name)
        return self.db

    async def disconnect(self) -> None:
        """Close Motor client connection cleanly."""
        if self.client is not None:
            self.client.close()
            self.client = None
            self.db = None
            logger.info("mongodb_disconnected")

    async def ping(self) -> bool:
        """Check MongoDB readiness."""
        return await self.check_readiness()

    async def check_readiness(self) -> bool:
        """Bounded connectivity and transaction-topology readiness probe."""
        if self.client is None:
            return False
        try:
            async def probe() -> bool:
                await self.client.admin.command("ping")
                topology = await self.client.admin.command("hello")
                return self._supports_transactions(topology)

            return await asyncio.wait_for(probe(), timeout=2.5)
        except Exception:
            return False

    @staticmethod
    def _supports_transactions(topology: dict) -> bool:
        wire_version = topology.get("maxWireVersion", 0)
        if topology.get("setName"):
            return wire_version >= 7
        if topology.get("msg") == "isdbgrid":
            return wire_version >= 8
        return False

    async def ensure_indexes(self) -> None:
        """Create indexes across all VIGIL AI collections."""
        if self.db is None:
            return

        await self._migrate_policy_idempotency_keys()

        # conversations
        await self.db.conversations.create_index([("conversation_id", ASCENDING)], unique=True)
        await self.db.conversations.create_index([("agent_id", ASCENDING), ("timestamp", DESCENDING)])
        await self.db.conversations.create_index([("status", ASCENDING), ("timestamp", DESCENDING)])
        await self.db.conversations.create_index([("max_severity", ASCENDING)])
        await self.db.conversations.create_index([("risk_score", DESCENDING)])
        await self.db.conversations.create_index([("violation_categories", ASCENDING)])
        await self.db.conversations.create_index([("is_simulated", ASCENDING), ("timestamp", DESCENDING)])
        await self.db.conversations.create_index(
            [
                ("persistence_state", ASCENDING),
                ("evaluated_at", ASCENDING),
                ("conversation_id", ASCENDING),
            ]
        )

        # violations
        await self.db.violations.create_index([("violation_id", ASCENDING)], unique=True)
        await self.db.violations.create_index([("conversation_id", ASCENDING)])
        await self.db.violations.create_index([("category", ASCENDING), ("severity", ASCENDING)])
        await self.db.violations.create_index([("detected_at", DESCENDING)])
        await self.db.violations.create_index([("policy_id", ASCENDING)])

        # policies & policy_versions
        await self.db.policies.create_index([("policy_id", ASCENDING)], unique=True)
        await self.db.policies.create_index([("enabled", ASCENDING), ("category", ASCENDING)])
        await self.db.policy_versions.create_index(
            [("policy_id", ASCENDING), ("version", DESCENDING)], unique=True
        )
        await self.db.policy_versions.create_index([("changed_at", DESCENDING)])
        await self.db.policy_versions.create_index(
            [("idempotency_scope", ASCENDING), ("idempotency_key", ASCENDING)],
            unique=True,
            partialFilterExpression={
                "idempotency_scope": {"$type": "string", "$gt": ""},
                "idempotency_key": {"$type": "string", "$gt": ""},
            },
        )

        # evaluation_failures
        await self.db.evaluation_failures.create_index([("failure_id", ASCENDING)], unique=True)
        await self.db.evaluation_failures.create_index([("conversation_id", ASCENDING)])
        await self.db.evaluation_failures.create_index([("failed_at", DESCENDING)])

        # adversarial_test_runs
        await self.db.adversarial_test_runs.create_index([("run_id", ASCENDING)], unique=True)
        await self.db.adversarial_test_runs.create_index([("created_at", DESCENDING)])

        # simulation_jobs
        await self.db.simulation_jobs.create_index([("job_id", ASCENDING)], unique=True)
        await self.db.simulation_jobs.create_index([("created_at", DESCENDING)])

    async def _migrate_policy_idempotency_keys(self) -> None:
        """Replace the legacy global sparse index and conservatively scope old keys."""
        collection = self.db.policy_versions
        indexes = await collection.index_information()
        if "idempotency_key_1" in indexes:
            await collection.drop_index("idempotency_key_1")

        cursor = collection.find(
            {
                "idempotency_key": {"$type": "string", "$ne": ""},
                "idempotency_scope": None,
            }
        )
        async for doc in cursor:
            await collection.update_one(
                {"_id": doc["_id"], "idempotency_scope": {"$exists": False}},
                {
                    "$set": {
                        "idempotency_scope": "__legacy__",
                        "request_fingerprint": None,
                    }
                },
            )
