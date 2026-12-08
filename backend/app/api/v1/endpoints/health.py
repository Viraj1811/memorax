"""Liveness and readiness probes."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Response

from app.api.deps import DbSession, SettingsDep
from app.schemas.health import HealthResponse, ReadinessResponse
from app.services.health import run_readiness

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Liveness probe")
def health(settings: SettingsDep) -> HealthResponse:
    """Reports that the API process is running. Does not touch the database."""
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env.value,
        timestamp=datetime.now(UTC),
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={503: {"model": ReadinessResponse, "description": "Not ready"}},
    summary="Readiness probe",
)
def ready(response: Response, session: DbSession) -> ReadinessResponse:
    """Verifies database connectivity and that migrations are up to date."""
    result = run_readiness(session)
    if result.status != "ready":
        response.status_code = 503
    return result
