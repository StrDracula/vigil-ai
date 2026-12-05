"""Policy Management and Version History API endpoints."""

from typing import List
from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import get_policy_service
from app.core.auth import AuthenticatedUser, require_admin, require_authenticated
from app.core.exceptions import PolicyConflictError, PolicyNotFoundError
from app.models.policy import (
    PolicyCreateRequest,
    PolicyRecord,
    PolicyToggleRequest,
    PolicyUpdateRequest,
    PolicyVersionRecord,
)
from app.services.policy_service import PolicyService

router = APIRouter(
    prefix="/api/v1/policies",
    tags=["Policy Management"],
    dependencies=[Depends(require_authenticated)],
)


@router.get("", response_model=List[PolicyRecord])
async def list_policies(
    enabled_only: bool = Query(default=False),
    service: PolicyService = Depends(get_policy_service),
):
    """List all configured safety policies and their execution stats."""
    return await service.list_policies(enabled_only=enabled_only)


@router.post("", response_model=PolicyRecord, status_code=201)
async def create_policy(
    payload: PolicyCreateRequest,
    service: PolicyService = Depends(get_policy_service),
    actor: AuthenticatedUser = Depends(require_admin),
):
    """Create a new safety policy and record initial v1 audit entry."""
    try:
        return await service.create_policy(payload, actor_id=actor.username)
    except PolicyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/{policy_id}", response_model=PolicyRecord)
async def get_policy(
    policy_id: str,
    service: PolicyService = Depends(get_policy_service),
):
    try:
        return await service.get_policy(policy_id)
    except PolicyNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.put("/{policy_id}", response_model=PolicyRecord)
async def update_policy(
    policy_id: str,
    payload: PolicyUpdateRequest,
    service: PolicyService = Depends(get_policy_service),
    actor: AuthenticatedUser = Depends(require_admin),
):
    """Update policy configuration and append an immutable version record (Invariant #8)."""
    try:
        return await service.update_policy(policy_id, payload, actor_id=actor.username)
    except PolicyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except PolicyNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.patch("/{policy_id}/toggle", response_model=PolicyRecord)
async def toggle_policy(
    policy_id: str,
    payload: PolicyToggleRequest,
    service: PolicyService = Depends(get_policy_service),
    actor: AuthenticatedUser = Depends(require_admin),
):
    """Enable or disable a policy with version audit tracking."""
    try:
        return await service.toggle_policy(policy_id, payload, actor_id=actor.username)
    except PolicyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except PolicyNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.delete("/{policy_id}")
async def delete_policy(
    policy_id: str,
    idempotency_key: str = Query(..., min_length=8, max_length=128, pattern=r".*\S.*"),
    deleted_by: str = Query(default="security-admin"),
    expected_version: int | None = Query(default=None, ge=1),
    service: PolicyService = Depends(get_policy_service),
    actor: AuthenticatedUser = Depends(require_admin),
):
    try:
        await service.delete_policy(
            policy_id,
            idempotency_key=idempotency_key,
            deleted_by=actor.username,
            expected_version=expected_version,
            actor_id=actor.username,
        )
        return {"deleted": True, "policy_id": policy_id}
    except PolicyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except PolicyNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/{policy_id}/versions", response_model=List[PolicyVersionRecord])
async def list_policy_versions(
    policy_id: str,
    service: PolicyService = Depends(get_policy_service),
):
    """Retrieve immutable version audit trail for a policy."""
    return await service.list_versions(policy_id)
