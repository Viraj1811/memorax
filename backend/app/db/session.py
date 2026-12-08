"""Engine and session factory construction."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from fastapi import Request
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool, StaticPool

from app.core.config import Settings


def _enable_sqlite_foreign_keys(engine: Engine, *, is_memory: bool = False) -> None:
    """Enable SQLite FK enforcement, WAL mode, busy timeout, and atomic SAVEPOINT BEGIN."""

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection: Any, _: Any) -> None:
        dbapi_connection.isolation_level = None
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=15000")
        if not is_memory:
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()

    @event.listens_for(engine, "begin")
    def _emit_sqlite_begin(conn: Any) -> None:
        conn.exec_driver_sql("BEGIN" if is_memory else "BEGIN IMMEDIATE")


def build_engine(settings: Settings, *, null_pool: bool = False) -> Engine:
    """Create an engine. No connection is opened until the first query."""
    url = make_url(settings.database_url)
    kwargs: dict[str, Any] = {"echo": settings.db_echo}

    is_memory_sqlite = False
    if url.get_backend_name() == "sqlite":
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 15.0}
        if url.database in (None, "", ":memory:"):
            kwargs["poolclass"] = StaticPool
            is_memory_sqlite = True
    else:
        kwargs["pool_pre_ping"] = True
        kwargs["connect_args"] = {
            "connect_timeout": settings.db_connect_timeout_seconds,
            # Disable server-side prepared statements so the app also works behind
            # a transaction-mode pooler such as Supabase's port 6543 pooler.
            "prepare_threshold": None,
        }
        if null_pool:
            kwargs["poolclass"] = NullPool
        else:
            kwargs["pool_size"] = settings.db_pool_size
            kwargs["max_overflow"] = settings.db_max_overflow
            kwargs["pool_timeout"] = settings.db_pool_timeout_seconds

    engine = create_engine(url, **kwargs)
    if url.get_backend_name() == "sqlite":
        _enable_sqlite_foreign_keys(engine, is_memory=is_memory_sqlite)
    return engine


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db(request: Request) -> Iterator[Session]:
    """FastAPI dependency yielding one database session per request."""
    factory: sessionmaker[Session] = request.app.state.session_factory
    with factory() as session:
        yield session
