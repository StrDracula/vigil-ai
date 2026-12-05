"""FastAPI entrypoint for VIGIL AI backend."""

from contextlib import asynccontextmanager
import json
import time
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes_auth import router as auth_router
from app.api.middleware import RequestBodySecurityMiddleware
from app.api.routes_conversations import router as conversations_router
from app.api.routes_dashboard import router as dashboard_router
from app.api.routes_health import router as health_router
from app.api.routes_lab import router as lab_router
from app.api.routes_policies import router as policies_router
from app.api.routes_reports import router as reports_router
from app.api.routes_simulator import router as simulator_router
from app.core.auth import AuthManager
from app.core.config import get_settings
from app.core.exceptions import EvaluationFailureError, InvariantViolationError
from app.core.logging import configure_logging, get_logger
from app.core.safe_errors import public_validation_errors
from app.database.mongo import MongoManager
from app.database.repositories import RepositoryContainer
from app.database.seed import seed_initial_data
from app.services.pipeline import EvaluationPipeline
from app.services.risk_aggregator import RiskAggregator
from app.services.simulator_service import SimulatorService
from app.monitoring.metrics import metrics_registry

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)

    app.state.startup_complete = False
    mongo_manager = MongoManager(settings.mongodb_uri, settings.mongodb_db_name)
    db = await mongo_manager.connect()
    repos = RepositoryContainer(db)

    risk_aggregator = RiskAggregator(
        threshold_warning=settings.risk_threshold_warning,
        threshold_flagged=settings.risk_threshold_flagged,
    )
    pipeline = EvaluationPipeline(
        repos=repos,
        risk_aggregator=risk_aggregator,
        evaluation_version=settings.evaluation_engine_version,
        queue_max_size=settings.pipeline_queue_max_size,
    )
    simulator = SimulatorService(repos=repos, pipeline=pipeline)

    app.state.mongo_manager = mongo_manager
    app.state.repos = repos
    app.state.pipeline = pipeline
    app.state.simulator = simulator
    app.state.auth_manager = AuthManager(settings)

    if settings.seed_sample_data:
        await seed_initial_data(
            repos=repos,
            pipeline=pipeline,
            conversation_count=settings.seed_conversation_count,
        )

    await pipeline.recover_incomplete_audits()
    await pipeline.start_workers(worker_count=settings.pipeline_worker_count)
    app.state.startup_complete = True
    logger.info("vigil_ai_started", version=settings.app_version)

    try:
        yield
    finally:
        app.state.startup_complete = False
        await pipeline.stop_workers()
        await mongo_manager.disconnect()
        logger.info("vigil_ai_stopped")


def create_app(use_lifespan: bool = True) -> FastAPI:
    """Create configured FastAPI application instance."""
    settings = get_settings()
    app = FastAPI(
        title="VIGIL AI — Voice Agent Safety & Invariant Verification Platform",
        version=settings.app_version,
        lifespan=lifespan if use_lifespan else None,
    )
    app.state.startup_complete = False
    app.add_middleware(
        RequestBodySecurityMiddleware,
        max_body_bytes=settings.max_request_body_bytes,
        max_json_nesting=settings.max_json_nesting,
    )

    @app.middleware("http")
    async def observe_http_requests(request: Request, call_next):
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            route = request.scope.get("route")
            route_template = getattr(route, "path", "unmatched")
            metrics_registry.record_http_request(
                request.method,
                route_template,
                status_code,
                time.perf_counter() - started,
            )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(InvariantViolationError)
    async def invariant_exception_handler(_: Request, exc: InvariantViolationError):
        logger.error("safety_invariant_failure", error_type=type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={"error": "InvariantViolation", "detail": "Safety verification could not be completed."},
        )

    @app.exception_handler(EvaluationFailureError)
    async def eval_failure_handler(_: Request, exc: EvaluationFailureError):
        logger.error(
            "evaluation_failure_response",
            stage=exc.stage,
            error_type=type(exc).__name__,
        )
        return JSONResponse(
            status_code=500,
            content={
                "error": "EvaluationFailure",
                "stage": exc.stage,
                "detail": "Evaluation could not be confirmed. Retry with the same conversation ID and request.",
            },
        )

    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(_: Request, exc: RequestValidationError):
        errors = exc.errors()
        malformed_json = any(error.get("type") == "json_invalid" for error in errors)
        return JSONResponse(
            status_code=400 if malformed_json else 422,
            content={"detail": public_validation_errors(exc)},
        )

    @app.exception_handler(json.JSONDecodeError)
    async def malformed_json_handler(_: Request, __: json.JSONDecodeError):
        return JSONResponse(
            status_code=400,
            content={"error": "MalformedJSON", "detail": "Malformed JSON request body."},
        )

    @app.exception_handler(Exception)
    async def unexpected_exception_handler(request: Request, exc: Exception):
        route = request.scope.get("route")
        logger.error(
            "unhandled_request_error",
            route=getattr(route, "path", "unmatched"),
            error_type=type(exc).__name__,
        )
        return JSONResponse(
            status_code=500,
            content={"error": "InternalServerError", "detail": "An unexpected server error occurred."},
        )

    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(dashboard_router)
    app.include_router(conversations_router)
    app.include_router(policies_router)
    app.include_router(lab_router)
    app.include_router(reports_router)
    app.include_router(simulator_router)

    return app


app = create_app()
