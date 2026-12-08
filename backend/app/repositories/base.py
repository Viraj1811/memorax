"""Shared repository helpers: UTC normalization, canonical hashing, and atomic transactions."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session


def as_utc(dt: datetime) -> datetime:
    """Return a timezone-aware UTC datetime (normalizing naive SQLite values)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def as_utc_optional(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return as_utc(dt)


def canonical_json_hash(payload: Any) -> str:
    """Deterministic SHA-256 hex digest of a JSON-serializable structure."""
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


def text_sha256(text: str) -> str:
    """SHA-256 hex digest of normalized text."""
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def escape_like(value: str) -> str:
    """Escape SQL LIKE wildcards so user filter strings match literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@contextmanager
def atomic_write(session: Session, *, commit: bool = True) -> Iterator[None]:
    """Execute repository writes atomically, rolling back cleanly on failure."""
    if commit:
        try:
            yield
            session.commit()
        except Exception:
            session.rollback()
            raise
    else:
        with session.begin_nested():
            yield
            session.flush()
