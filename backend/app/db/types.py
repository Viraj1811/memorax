"""Cross-dialect SQLAlchemy column types (PostgreSQL JSONB/pgvector + SQLite)."""

from __future__ import annotations

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON
from sqlalchemy.dialects.postgresql import JSONB

from app.core.config import get_configured_embedding_dimension

JsonVariant = JSON().with_variant(JSONB(), "postgresql")


def embedding_column_type(dim: int | None = None) -> Vector:
    """Return a pgvector Vector column configured to the model's embedding dimension."""
    return Vector(dim if dim is not None else get_configured_embedding_dimension())
