"""FastAPI dependency providers backed by application state."""

from fastapi import Request

from app.database.repositories import RepositoryContainer
from app.services.analytics_service import AnalyticsService
from app.services.lab_service import AdversarialLabService
from app.services.pipeline import EvaluationPipeline
from app.services.policy_service import PolicyService
from app.services.simulator_service import SimulatorService


def get_repos(request: Request) -> RepositoryContainer:
    return request.app.state.repos


def get_pipeline(request: Request) -> EvaluationPipeline:
    return request.app.state.pipeline


def get_policy_service(request: Request) -> PolicyService:
    return PolicyService(request.app.state.repos.policies)


def get_analytics_service(request: Request) -> AnalyticsService:
    return AnalyticsService(request.app.state.repos)


def get_lab_service(request: Request) -> AdversarialLabService:
    return AdversarialLabService(request.app.state.repos, request.app.state.pipeline)


def get_simulator_service(request: Request) -> SimulatorService:
    return request.app.state.simulator
