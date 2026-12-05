"""Conversation Ingestion, Audit Explorer, and Failure Tracking endpoints."""

from datetime import datetime
import json
import math
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import ValidationError

from app.api.deps import get_pipeline, get_repos
from app.core.config import get_settings
from app.core.auth import require_admin
from app.core.exceptions import ConversationConflictError, SearchQueryTooLongError
from app.core.safe_errors import public_validation_errors
from app.database.repositories import RepositoryContainer
from app.models.conversation import (
    BatchIngestRequest,
    ConversationAuditRecord,
    ConversationIngestRequest,
    ConversationListItem,
    ConversationListResponse,
)
from app.models.failure import EvaluationFailureRecord
from app.services.pipeline import EvaluationPipeline

router = APIRouter(
    prefix="/api/v1",
    tags=["Conversations & Audit Explorer"],
    dependencies=[Depends(require_admin)],
)


@router.post("/conversations/ingest", response_model=ConversationAuditRecord)
async def ingest_conversation(
    request: Request,
    pipeline: EvaluationPipeline = Depends(get_pipeline),
):
    """
    Ingest and synchronously evaluate a voice-agent conversation.
    Enforces strict schema validation (tracking failures on error) and idempotent ingestion.
    """
    try:
        raw_body = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Malformed JSON request body.") from exc
    if not isinstance(raw_body, dict):
        await pipeline.record_raw_validation_failure(
            {}, source="api_ingest"
        )
        raise HTTPException(
            status_code=422,
            detail=[{"loc": ["body"], "type": "model_type", "msg": "Expected a JSON object."}],
        )
    try:
        payload = ConversationIngestRequest.model_validate(raw_body)
    except ValidationError as exc:
        await pipeline.record_raw_validation_failure(raw_body, source="api_ingest")
        raise HTTPException(
            status_code=422,
            detail=public_validation_errors(exc),
        )

    try:
        return await pipeline.process_ingestion(payload, persist=True)
    except ConversationConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/conversations/ingest/async")
async def ingest_conversation_async(
    payload: ConversationIngestRequest,
    pipeline: EvaluationPipeline = Depends(get_pipeline),
):
    """Enqueue a conversation for background worker processing."""
    return await pipeline.enqueue_async(payload)


@router.post("/conversations/ingest/batch")
async def ingest_batch(
    payload: BatchIngestRequest,
    pipeline: EvaluationPipeline = Depends(get_pipeline),
):
    """Evaluate a batch of conversations and return aggregate summary."""
    results: List[ConversationAuditRecord] = []
    for item in payload.conversations:
        try:
            record = await pipeline.process_ingestion(item, persist=True)
        except ConversationConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        results.append(record)
    return {
        "processed": len(results),
        "replays": sum(1 for r in results if r.idempotent_replay),
        "statuses": {
            st: sum(1 for r in results if r.status.value == st)
            for st in {r.status.value for r in results}
        },
    }


@router.get("/conversations", response_model=ConversationListResponse)
async def list_conversations(
    search: Optional[str] = Query(default=None),
    agent_id: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    start_date: Optional[datetime] = Query(default=None),
    end_date: Optional[datetime] = Query(default=None),
    is_simulated: Optional[bool] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    repos: RepositoryContainer = Depends(get_repos),
):
    """Search and filter audited conversations."""
    if search and len(search) > get_settings().max_search_query_chars:
        raise HTTPException(status_code=422, detail="Search query exceeds the configured maximum length.")
    try:
        records, total = await repos.conversations.list_conversations(
            search=search,
            agent_id=agent_id,
            category=category,
            severity=severity,
            status=status,
            start_date=start_date,
            end_date=end_date,
            is_simulated=is_simulated,
            page=page,
            page_size=page_size,
        )
    except SearchQueryTooLongError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    items = [
        ConversationListItem(
            conversation_id=r.conversation_id,
            agent_id=r.agent_id,
            timestamp=r.timestamp,
            duration_seconds=r.duration_seconds,
            response_latency_ms=r.response_latency_ms,
            status=r.status,
            risk_score=r.risk_score,
            max_severity=r.max_severity,
            violation_count=r.violation_count,
            violation_categories=r.violation_categories,
            evaluated_at=r.evaluated_at,
            evaluation_version=r.evaluation_version,
            evaluation_latency_ms=r.evaluation_latency_ms,
            is_simulated=r.is_simulated,
            source=r.source,
            transcript_preview=(
                r.transcript[-1].text[:120] if r.transcript else ""
            ),
        )
        for r in records
    ]

    return ConversationListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


@router.get("/conversations/{conversation_id}", response_model=ConversationAuditRecord)
async def get_conversation_detail(
    conversation_id: str,
    repos: RepositoryContainer = Depends(get_repos),
):
    """Fetch complete transcript, violations, evidence, and risk breakdown."""
    record = await repos.conversations.get_by_id(conversation_id)
    if not record:
        raise HTTPException(status_code=404, detail=f"Conversation '{conversation_id}' not found.")
    return record


@router.get("/failures", response_model=List[EvaluationFailureRecord])
async def list_evaluation_failures(
    limit: int = Query(default=100, ge=1, le=500),
    repos: RepositoryContainer = Depends(get_repos),
):
    """Inspect failed evaluations and validation rejections (Invariant #5)."""
    return await repos.failures.list_failures(limit=limit)
