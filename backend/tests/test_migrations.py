"""Alembic migration tests: upgrade/downgrade on SQLite and offline PostgreSQL DDL."""

from __future__ import annotations

import contextlib
import io
import os
from pathlib import Path

from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command
from app.core.config import BACKEND_DIR, get_settings

EXPECTED_TABLES = {
    "alembic_version",
    "workspaces",
    "api_keys",
    "sources",
    "memories",
    "memory_versions",
    "memory_relationships",
    "impact_events",
    "conflicts",
    "resolution_events",
    "ingestion_records",
    "conversations",
    "messages",
    "inference_metrics",
    "benchmark_results",
}


def _make_alembic_config(stdout: io.StringIO | None = None) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"), stdout=stdout or io.StringIO())
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return cfg


def test_alembic_upgrade_and_downgrade_sqlite(tmp_path: Path, monkeypatch: object) -> None:
    db_path = tmp_path / "migrations.db"
    monkeypatch.setenv("APP_ENV", "test")  # type: ignore[attr-defined]
    monkeypatch.setenv("DATABASE_URL", f"sqlite+pysqlite:///{db_path.as_posix()}")  # type: ignore[attr-defined]
    get_settings.cache_clear()
    try:
        cfg = _make_alembic_config()
        command.upgrade(cfg, "head")

        engine = create_engine(os.environ["DATABASE_URL"])
        try:
            tables = set(inspect(engine).get_table_names())
            assert EXPECTED_TABLES.issubset(tables)
        finally:
            engine.dispose()

        command.downgrade(cfg, "base")

        engine_after = create_engine(os.environ["DATABASE_URL"])
        try:
            remaining = set(inspect(engine_after).get_table_names())
            assert remaining == {"alembic_version"}
        finally:
            engine_after.dispose()
    finally:
        get_settings.cache_clear()


def test_alembic_offline_postgresql_sql_includes_pgvector(monkeypatch: object) -> None:
    monkeypatch.setenv("APP_ENV", "development")  # type: ignore[attr-defined]
    monkeypatch.setenv(  # type: ignore[attr-defined]
        "DATABASE_URL", "postgresql+psycopg://memorax:pw@localhost:5432/memorax"
    )
    monkeypatch.setenv("EMBEDDING_DIMENSION", "384")  # type: ignore[attr-defined]
    get_settings.cache_clear()
    try:
        sql_out = io.StringIO()
        cfg = _make_alembic_config()
        with contextlib.redirect_stdout(sql_out):
            command.upgrade(cfg, "head", sql=True)
        ddl = sql_out.getvalue()
        assert "CREATE EXTENSION IF NOT EXISTS vector" in ddl
        assert "VECTOR(384)" in ddl
        assert "CREATE TABLE memory_versions" in ddl
        assert "USING hnsw" in ddl
    finally:
        get_settings.cache_clear()
