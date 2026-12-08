"""Liveness/readiness checks, including validation of the database configuration."""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime
from functools import lru_cache

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import BACKEND_DIR
from app.schemas.health import (
    CheckResult,
    MigrationCheck,
    ReadinessChecks,
    ReadinessResponse,
)

logger = logging.getLogger(__name__)


@lru_cache
def get_head_revision() -> str | None:
    """The newest revision defined by the migration scripts shipped with the code."""
    config = Config()
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    try:
        return ScriptDirectory.from_config(config).get_current_head()
    except Exception:  # noqa: BLE001 - e.g. multiple heads; reported as an error check
        logger.exception("head_revision_unavailable")
        return None


def check_database(session: Session) -> CheckResult:
    started = time.perf_counter()
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        session.rollback()
        # The exception text may contain connection details, so only the class is logged.
        logger.warning("database_check_failed", extra={"error_type": type(exc).__name__})
        return CheckResult(status="error", detail="The database is unreachable.")
    latency = round((time.perf_counter() - started) * 1000, 2)
    return CheckResult(status="ok", latency_ms=latency)


def check_migrations(session: Session) -> MigrationCheck:
    head = get_head_revision()
    try:
        rows = session.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
    except SQLAlchemyError:
        session.rollback()
        return MigrationCheck(
            status="not_initialized",
            detail="Migrations have not been applied. Run `alembic upgrade head`.",
            head_revision=head,
        )

    current = ",".join(sorted(rows)) or None
    if current is None:
        return MigrationCheck(
            status="not_initialized",
            detail="Migrations have not been applied. Run `alembic upgrade head`.",
            head_revision=head,
        )
    if head is None:
        return MigrationCheck(
            status="error",
            detail="Could not determine the expected migration revision.",
            current_revision=current,
        )
    if current == head:
        return MigrationCheck(status="ok", current_revision=current, head_revision=head)
    return MigrationCheck(
        status="pending",
        detail=f"Database is at {current} but the code expects {head}. Run `alembic upgrade head`.",
        current_revision=current,
        head_revision=head,
    )


def run_readiness(session: Session) -> ReadinessResponse:
    database = check_database(session)
    if database.status == "ok":
        migrations = check_migrations(session)
    else:
        migrations = MigrationCheck(
            status="skipped", detail="Skipped because the database is unavailable."
        )
    ready = database.status == "ok" and migrations.status == "ok"
    return ReadinessResponse(
        status="ready" if ready else "not_ready",
        timestamp=datetime.now(UTC),
        checks=ReadinessChecks(database=database, migrations=migrations),
    )
