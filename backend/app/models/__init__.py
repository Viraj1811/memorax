"""Import every model here so Alembic and Base.metadata see all tables."""

from app.models.api_key import ApiKey, ApiKeyRole
from app.models.conflict import (
    Conflict,
    ConflictSeverity,
    ConflictStatus,
    ConflictType,
    IngestionRecord,
    ResolutionAction,
    ResolutionActorType,
    ResolutionEvent,
)
from app.models.conversation import Conversation, ConversationStatus, Message, MessageRole
from app.models.memory import Memory, MemoryStatus, MemoryVersion
from app.models.memory_relationship import (
    ImpactEvent,
    ImpactPriority,
    ImpactStatus,
    MemoryRelationship,
    RelationshipProvenance,
    RelationshipType,
)
from app.models.source import Source
from app.models.telemetry import BenchmarkResult, InferenceMetric
from app.models.workspace import Workspace

__all__ = [
    "ApiKey",
    "ApiKeyRole",
    "BenchmarkResult",
    "Conflict",
    "ConflictSeverity",
    "ConflictStatus",
    "ConflictType",
    "Conversation",
    "ConversationStatus",
    "ImpactEvent",
    "ImpactPriority",
    "ImpactStatus",
    "InferenceMetric",
    "IngestionRecord",
    "Memory",
    "MemoryRelationship",
    "MemoryStatus",
    "MemoryVersion",
    "Message",
    "MessageRole",
    "RelationshipProvenance",
    "RelationshipType",
    "ResolutionAction",
    "ResolutionActorType",
    "ResolutionEvent",
    "Source",
    "Workspace",
]
