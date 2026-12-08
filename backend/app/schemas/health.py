"""Health and readiness response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

CheckStatus = Literal["ok", "error", "pending", "not_initialized", "skipped"]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    environment: str
    timestamp: datetime


class CheckResult(BaseModel):
    status: CheckStatus
    detail: str | None = None
    latency_ms: float | None = None


class MigrationCheck(CheckResult):
    current_revision: str | None = None
    head_revision: str | None = None


class ReadinessChecks(BaseModel):
    database: CheckResult
    migrations: MigrationCheck


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    timestamp: datetime
    checks: ReadinessChecks
