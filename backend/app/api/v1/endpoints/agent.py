"""Phase 7 chat, conversation persistence, and external AI agent REST endpoints."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator

from fastapi import APIRouter, Query, status
from fastapi.responses import StreamingResponse

from app.api.deps import AuthDep, DbSession, EmbeddingProviderDep, LLMProviderDep
from app.schemas.agent import (
    AgentMemoryIngestRequest,
    AgentMemoryIngestResponse,
    AgentRetrieveRequest,
    AgentRetrieveResponse,
    ChatRequest,
    ChatResponse,
    ConversationDetailResponse,
    ConversationListResponse,
)
from app.schemas.common import ErrorResponse
from app.services.agent import AgentService

router = APIRouter(tags=["agent"])
_agent_service = AgentService()

_AUTH_ERRORS: dict[int | str, dict[str, object]] = {
    401: {"model": ErrorResponse, "description": "Missing or invalid API key"},
}


@router.post(
    "/chat",
    response_model=ChatResponse,
    summary="Chat with the context-aware MemoraX AI agent (supports SSE streaming)",
    responses={
        **_AUTH_ERRORS,
        404: {"model": ErrorResponse, "description": "Conversation not found"},
        503: {"model": ErrorResponse, "description": "AI provider not configured"},
    },
)
def chat_with_agent(
    payload: ChatRequest,
    context: AuthDep,
    session: DbSession,
    llm_provider: LLMProviderDep,
    embedding_provider: EmbeddingProviderDep,
) -> ChatResponse | StreamingResponse:
    """Handle conversational turns with intent routing, memory retrieval, and persistence."""
    result = _agent_service.chat(
        session,
        workspace_id=context.workspace_id,
        payload=payload,
        llm_provider=llm_provider,
        embedding_provider=embedding_provider,
        actor_id=str(context.api_key_id),
    )
    if not payload.stream:
        return result

    def _sse_stream() -> Iterator[str]:
        meta = json.dumps(
            {
                "conversation_id": str(result.conversation_id),
                "intent": result.intent,
                "certainty_level": result.certainty_level,
            }
        )
        yield f"event: metadata\ndata: {meta}\n\n"
        words = result.answer.split(" ")
        for idx in range(0, len(words), 6):
            chunk = " ".join(words[idx : idx + 6])
            if idx + 6 < len(words):
                chunk += " "
            yield f"event: token\ndata: {json.dumps({'delta': chunk})}\n\n"
        yield f"event: done\ndata: {result.model_dump_json()}\n\n"

    return StreamingResponse(_sse_stream(), media_type="text/event-stream")


@router.get(
    "/conversations",
    response_model=ConversationListResponse,
    summary="List chat conversations within the current workspace",
    responses=_AUTH_ERRORS,
)
def list_conversations(
    context: AuthDep,
    session: DbSession,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> ConversationListResponse:
    """List workspace-isolated conversations ordered by recent activity."""
    return _agent_service.list_conversations(
        session,
        workspace_id=context.workspace_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailResponse,
    summary="Get a workspace conversation and its persisted message history",
    responses={
        **_AUTH_ERRORS,
        404: {"model": ErrorResponse, "description": "Conversation not found"},
    },
)
def get_conversation(
    conversation_id: uuid.UUID,
    context: AuthDep,
    session: DbSession,
) -> ConversationDetailResponse:
    """Retrieve a conversation with ordered turns, retrieved memory IDs, and decision summaries."""
    return _agent_service.get_conversation_detail(
        session,
        workspace_id=context.workspace_id,
        conversation_id=conversation_id,
    )


@router.post(
    "/agent/memory",
    response_model=AgentMemoryIngestResponse,
    status_code=status.HTTP_201_CREATED,
    summary="External AI agent REST endpoint to ingest facts via conflict resolution",
    responses={
        **_AUTH_ERRORS,
        409: {"model": ErrorResponse, "description": "Idempotency conflict"},
        503: {"model": ErrorResponse, "description": "AI provider not configured"},
    },
)
def ingest_agent_memory(
    payload: AgentMemoryIngestRequest,
    context: AuthDep,
    session: DbSession,
    llm_provider: LLMProviderDep,
    embedding_provider: EmbeddingProviderDep,
) -> AgentMemoryIngestResponse:
    """Ingest external agent claims or verified evidence through ConflictResolutionEngine."""
    return _agent_service.ingest_agent_memory(
        session,
        workspace_id=context.workspace_id,
        payload=payload,
        llm_provider=llm_provider,
        embedding_provider=embedding_provider,
    )


@router.post(
    "/agent/retrieve",
    response_model=AgentRetrieveResponse,
    summary="External AI agent REST endpoint for context- and time-aware grounded retrieval",
    responses=_AUTH_ERRORS,
)
def retrieve_agent_memory(
    payload: AgentRetrieveRequest,
    context: AuthDep,
    session: DbSession,
    llm_provider: LLMProviderDep,
    embedding_provider: EmbeddingProviderDep,
) -> AgentRetrieveResponse:
    """Execute the 9-stage retrieval pipeline returning citations, conflicts, and telemetry."""
    return _agent_service.retrieve(
        session,
        workspace_id=context.workspace_id,
        payload=payload,
        llm_provider=llm_provider,
        embedding_provider=embedding_provider,
    )
