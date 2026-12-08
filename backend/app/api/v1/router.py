"""Version 1 API router."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.endpoints import (
    agent,
    analytics,
    auth,
    conflicts,
    graph,
    health,
    memories,
    resolutions,
    workspaces,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(workspaces.router)
api_router.include_router(memories.router)
api_router.include_router(conflicts.router)
api_router.include_router(resolutions.router)
api_router.include_router(graph.router)
api_router.include_router(agent.router)
api_router.include_router(analytics.router)
