"""Deterministic, idempotent seed script with clearly labeled synthetic software-company data.

Run from ``backend/``:
    python -m app.db.seed
"""

from __future__ import annotations

import logging
import math
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import build_engine, build_session_factory
from app.models.conflict import (
    Conflict,
    ConflictSeverity,
    ConflictStatus,
    ConflictType,
    ResolutionAction,
    ResolutionActorType,
    ResolutionEvent,
)
from app.models.conversation import Conversation, ConversationStatus, Message, MessageRole
from app.models.memory import Memory, MemoryStatus, MemoryVersion
from app.models.memory_relationship import MemoryRelationship, RelationshipType
from app.models.source import Source
from app.models.telemetry import BenchmarkResult, InferenceMetric
from app.models.workspace import Workspace
from app.repositories.base import text_sha256

logger = logging.getLogger(__name__)

_SEED_NAMESPACE = uuid.UUID("8b2d3c4a-5e6f-4a7b-8c9d-0e1f2a3b4c5d")
SEED_WORKSPACE_SLUG = "northstar-cloud-synthetic"
SEED_WORKSPACE_NAME = "Northstar Cloud Systems [SYNTHETIC DEMO]"


def _seed_uuid(label: str) -> uuid.UUID:
    return uuid.uuid5(_SEED_NAMESPACE, label)


def _deterministic_embedding(seed_index: int, dimension: int) -> list[float]:
    raw = [math.sin((seed_index + 1) * (i + 1) * 0.13) for i in range(dimension)]
    norm = math.sqrt(sum(v * v for v in raw)) or 1.0
    return [round(v / norm, 6) for v in raw]


@dataclass(frozen=True)
class SeedSummary:
    workspace_id: uuid.UUID
    workspace_slug: str
    created_workspace: bool
    sources: int
    memories: int
    memory_versions: int
    relationships: int
    conflicts: int
    resolution_events: int
    conversations: int
    messages: int
    inference_metrics: int
    benchmark_results: int


def seed_synthetic_company_data(
    session: Session, *, embedding_dimension: int = 384
) -> SeedSummary:
    """Insert deterministic synthetic software-company data idempotently."""
    ws_id = _seed_uuid("workspace:northstar-cloud-synthetic")
    t0 = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    t_jan05 = datetime(2026, 1, 5, 10, 0, tzinfo=UTC)
    t_jan12 = datetime(2026, 1, 12, 14, 30, tzinfo=UTC)
    t_feb01 = datetime(2026, 2, 1, 0, 0, tzinfo=UTC)
    t_feb02 = datetime(2026, 2, 2, 9, 0, tzinfo=UTC)
    t_feb10 = datetime(2026, 2, 10, 11, 15, tzinfo=UTC)
    t_feb14 = datetime(2026, 2, 14, 16, 45, tzinfo=UTC)
    t_feb20 = datetime(2026, 2, 20, 8, 30, tzinfo=UTC)

    existing_ws = session.execute(
        select(Workspace).where(Workspace.slug == SEED_WORKSPACE_SLUG)
    ).scalar_one_or_none()
    if existing_ws is not None:
        return SeedSummary(
            workspace_id=existing_ws.id,
            workspace_slug=existing_ws.slug,
            created_workspace=False,
            sources=0,
            memories=0,
            memory_versions=0,
            relationships=0,
            conflicts=0,
            resolution_events=0,
            conversations=0,
            messages=0,
            inference_metrics=0,
            benchmark_results=0,
        )

    workspace = Workspace(
        id=ws_id,
        owner_id="synthetic-org-northstar",
        name=SEED_WORKSPACE_NAME,
        slug=SEED_WORKSPACE_SLUG,
        created_at=t0,
        updated_at=t_feb20,
    )
    session.add(workspace)
    session.flush()

    # --- Sources (synthetic provenance) -------------------------------------------------
    src_adr_mysql = Source(
        id=_seed_uuid("source:adr-004"),
        workspace_id=ws_id,
        source_type="confluence",
        source_identifier="SYNTHETIC-ADR-004",
        title="[SYNTHETIC] ADR-004 Initial Core Database Selection",
        original_evidence=(
            "[SYNTHETIC] Northstar API v1 runs its primary transactional store on MySQL 8.0."
        ),
        source_timestamp=t_jan05,
        configured_reliability=0.92,
        content_hash=text_sha256(
            "[SYNTHETIC] Northstar API v1 runs its primary transactional store on MySQL 8.0."
        ),
        metadata_json={"synthetic": True, "author": "staff-architect@northstar.example"},
        created_at=t_jan05,
    )
    src_adr_pg = Source(
        id=_seed_uuid("source:adr-019"),
        workspace_id=ws_id,
        source_type="confluence",
        source_identifier="SYNTHETIC-ADR-019",
        title="[SYNTHETIC] ADR-019 PostgreSQL 16 + pgvector Cutover",
        original_evidence=(
            "[SYNTHETIC] Effective 2026-02-01, northstar-api primary database migrated to "
            "PostgreSQL 16 on AWS RDS Multi-AZ."
        ),
        source_timestamp=t_feb02,
        configured_reliability=0.96,
        content_hash=text_sha256(
            "[SYNTHETIC] Effective 2026-02-01, northstar-api primary database migrated to "
            "PostgreSQL 16 on AWS RDS Multi-AZ."
        ),
        metadata_json={"synthetic": True, "author": "principal-infra@northstar.example"},
        created_at=t_feb02,
    )
    src_infra_pr = Source(
        id=_seed_uuid("source:gh-pr-412"),
        workspace_id=ws_id,
        source_type="github",
        source_identifier="northstar/infra#412",
        title="[SYNTHETIC] Terraform production cluster region & OIDC config",
        original_evidence=(
            "[SYNTHETIC] Production EKS cluster deploys in aws:us-east-1; auth service issues "
            "15-minute OAuth 2.0 + OIDC JWTs."
        ),
        source_timestamp=t_jan12,
        configured_reliability=0.95,
        content_hash=text_sha256(
            "[SYNTHETIC] Production EKS cluster deploys in aws:us-east-1; auth service issues "
            "15-minute OAuth 2.0 + OIDC JWTs."
        ),
        metadata_json={"synthetic": True, "repo": "northstar/infra"},
        created_at=t_jan12,
    )
    src_sre_handbook = Source(
        id=_seed_uuid("source:sre-handbook-v3"),
        workspace_id=ws_id,
        source_type="confluence",
        source_identifier="SYNTHETIC-SRE-HANDBOOK-3",
        title="[SYNTHETIC] SRE Incident Response Policy",
        original_evidence=(
            "[SYNTHETIC] Sev-1 production incidents require initial engineering acknowledgement "
            "within 15 minutes."
        ),
        source_timestamp=t_feb10,
        configured_reliability=0.90,
        content_hash=text_sha256(
            "[SYNTHETIC] Sev-1 production incidents require initial engineering acknowledgement "
            "within 15 minutes."
        ),
        metadata_json={"synthetic": True, "team": "sre"},
        created_at=t_feb10,
    )
    src_slack_sla = Source(
        id=_seed_uuid("source:slack-sre-9921"),
        workspace_id=ws_id,
        source_type="slack",
        source_identifier="slack://sre-incidents/1771087500",
        title="[SYNTHETIC] Slack message proposing 5-minute Sev-1 SLA",
        original_evidence=(
            "[SYNTHETIC] @oncall-bot please note enterprise customers now expect a 5-minute "
            "Sev-1 acknowledgement SLA starting immediately."
        ),
        source_timestamp=t_feb14,
        configured_reliability=0.55,
        content_hash=text_sha256(
            "[SYNTHETIC] @oncall-bot please note enterprise customers now expect a 5-minute "
            "Sev-1 acknowledgement SLA starting immediately."
        ),
        metadata_json={"synthetic": True, "channel": "#sre-incidents"},
        created_at=t_feb14,
    )
    src_untrusted_note = Source(
        id=_seed_uuid("source:meeting-note-draft"),
        workspace_id=ws_id,
        source_type="meeting_transcript",
        source_identifier="SYNTHETIC-TRANSCRIPT-88",
        title="[SYNTHETIC] Unverified webhook security remark",
        original_evidence=(
            "[SYNTHETIC] Someone mentioned allowing unencrypted plaintext HTTP webhooks in prod."
        ),
        source_timestamp=t_feb20,
        configured_reliability=0.25,
        content_hash=text_sha256(
            "[SYNTHETIC] Someone mentioned allowing unencrypted plaintext HTTP webhooks in prod."
        ),
        metadata_json={"synthetic": True, "verified": False},
        created_at=t_feb20,
    )
    sources = [
        src_adr_mysql,
        src_adr_pg,
        src_infra_pr,
        src_sre_handbook,
        src_slack_sla,
        src_untrusted_note,
    ]
    session.add_all(sources)
    session.flush()

    # --- Memories & Bitemporal Versions -------------------------------------------------
    mem_db_id = _seed_uuid("memory:northstar-api.primary_database")
    mem_region_id = _seed_uuid("memory:northstar-api.cloud_region")
    mem_auth_id = _seed_uuid("memory:northstar-auth.token_protocol")
    mem_sla_15_id = _seed_uuid("memory:sre-policy.sev1_sla_15m")
    mem_sla_5_id = _seed_uuid("memory:sre-policy.sev1_sla_5m_disputed")
    mem_legacy_id = _seed_uuid("memory:legacy-billing.deployment_window")
    mem_cache_id = _seed_uuid("memory:northstar-cache.eviction_policy")
    mem_webhook_id = _seed_uuid("memory:northstar-api.allow_plaintext_webhooks")

    emb = [_deterministic_embedding(i, embedding_dimension) for i in range(9)]

    memories = [
        Memory(
            id=mem_db_id,
            workspace_id=ws_id,
            subject="northstar-api",
            predicate="primary_database",
            structured_value={
                "engine": "PostgreSQL",
                "version": "16",
                "deployment": "RDS Multi-AZ",
            },
            statement=(
                "[SYNTHETIC] northstar-api uses PostgreSQL 16 on AWS RDS Multi-AZ "
                "as its primary database."
            ),
            scope="service:northstar-api",
            context={"environment": "production", "synthetic": True},
            confidence=0.96,
            status=MemoryStatus.ACTIVE.value,
            latest_source_id=src_adr_pg.id,
            current_version_number=2,
            row_version=2,
            idempotency_key="seed:northstar-api:primary_database",
            valid_from=t_feb01,
            valid_to=None,
            recorded_at=t_feb02,
            embedding=emb[1],
            created_at=t_jan05,
            updated_at=t_feb02,
        ),
        Memory(
            id=mem_region_id,
            workspace_id=ws_id,
            subject="northstar-api",
            predicate="cloud_region",
            structured_value={"provider": "aws", "region": "us-east-1"},
            statement="[SYNTHETIC] northstar-api production cluster runs in AWS us-east-1.",
            scope="service:northstar-api",
            context={"environment": "production", "synthetic": True},
            confidence=0.95,
            status=MemoryStatus.ACTIVE.value,
            latest_source_id=src_infra_pr.id,
            current_version_number=1,
            row_version=1,
            idempotency_key="seed:northstar-api:cloud_region",
            valid_from=t_jan12,
            valid_to=None,
            recorded_at=t_jan12,
            embedding=emb[2],
            created_at=t_jan12,
            updated_at=t_jan12,
        ),
        Memory(
            id=mem_auth_id,
            workspace_id=ws_id,
            subject="northstar-auth",
            predicate="token_protocol",
            structured_value={"protocol": "OAuth 2.0 + OIDC", "jwt_ttl_minutes": 15},
            statement="[SYNTHETIC] northstar-auth issues 15-minute JWTs via OAuth 2.0 and OIDC.",
            scope="service:northstar-auth",
            context={"environment": "production", "synthetic": True},
            confidence=0.95,
            status=MemoryStatus.ACTIVE.value,
            latest_source_id=src_infra_pr.id,
            current_version_number=1,
            row_version=1,
            idempotency_key="seed:northstar-auth:token_protocol",
            valid_from=t_jan12,
            valid_to=None,
            recorded_at=t_jan12,
            embedding=emb[3],
            created_at=t_jan12,
            updated_at=t_jan12,
        ),
        Memory(
            id=mem_sla_15_id,
            workspace_id=ws_id,
            subject="sre-policy",
            predicate="sev1_response_sla_minutes",
            structured_value={"minutes": 15, "tier": "enterprise"},
            statement=(
                "[SYNTHETIC] Sev-1 production incidents require acknowledgement within 15 minutes."
            ),
            scope="team:sre",
            context={"policy": "incident-response", "synthetic": True},
            confidence=0.90,
            status=MemoryStatus.PENDING_REVIEW.value,
            latest_source_id=src_sre_handbook.id,
            current_version_number=1,
            row_version=1,
            idempotency_key="seed:sre-policy:sev1_sla_15m",
            valid_from=t_feb10,
            valid_to=None,
            recorded_at=t_feb10,
            embedding=emb[4],
            created_at=t_feb10,
            updated_at=t_feb14,
        ),
        Memory(
            id=mem_sla_5_id,
            workspace_id=ws_id,
            subject="sre-policy",
            predicate="sev1_response_sla_minutes",
            structured_value={"minutes": 5, "tier": "enterprise"},
            statement=(
                "[SYNTHETIC] Proposed Sev-1 acknowledgement SLA is 5 minutes per Slack message."
            ),
            scope="team:sre",
            context={"policy": "incident-response", "synthetic": True},
            confidence=0.55,
            status=MemoryStatus.DISPUTED.value,
            latest_source_id=src_slack_sla.id,
            current_version_number=1,
            row_version=1,
            idempotency_key="seed:sre-policy:sev1_sla_5m",
            valid_from=t_feb14,
            valid_to=None,
            recorded_at=t_feb14,
            embedding=emb[5],
            created_at=t_feb14,
            updated_at=t_feb14,
        ),
        Memory(
            id=mem_legacy_id,
            workspace_id=ws_id,
            subject="legacy-billing",
            predicate="deployment_window",
            structured_value={"day": "Friday", "utc_hour": 18},
            statement=(
                "[SYNTHETIC] Legacy billing service deployed on Fridays at 18:00 UTC "
                "before retirement."
            ),
            scope="service:legacy-billing",
            context={"environment": "production", "synthetic": True},
            confidence=0.88,
            status=MemoryStatus.HISTORICAL.value,
            latest_source_id=src_adr_mysql.id,
            current_version_number=1,
            row_version=1,
            idempotency_key="seed:legacy-billing:deployment_window",
            valid_from=t0,
            valid_to=t_feb01,
            recorded_at=t_jan05,
            embedding=emb[6],
            created_at=t_jan05,
            updated_at=t_feb01,
        ),
        Memory(
            id=mem_cache_id,
            workspace_id=ws_id,
            subject="northstar-cache",
            predicate="eviction_policy",
            structured_value={"policy": "noeviction"},
            statement=(
                "[SYNTHETIC] Redis session cache used noeviction prior to postmortem remediation."
            ),
            scope="service:northstar-cache",
            context={"environment": "production", "synthetic": True},
            confidence=0.80,
            status=MemoryStatus.INVALIDATED.value,
            latest_source_id=src_sre_handbook.id,
            current_version_number=1,
            row_version=1,
            idempotency_key="seed:northstar-cache:eviction_policy",
            valid_from=t_jan05,
            valid_to=t_feb10,
            recorded_at=t_jan05,
            embedding=emb[7],
            created_at=t_jan05,
            updated_at=t_feb10,
        ),
        Memory(
            id=mem_webhook_id,
            workspace_id=ws_id,
            subject="northstar-api",
            predicate="allow_plaintext_webhooks",
            structured_value={"allowed": True},
            statement=(
                "[SYNTHETIC] Unverified transcript claim that plaintext HTTP webhooks are allowed."
            ),
            scope="service:northstar-api",
            context={"environment": "production", "synthetic": True},
            confidence=0.25,
            status=MemoryStatus.REJECTED.value,
            latest_source_id=src_untrusted_note.id,
            current_version_number=1,
            row_version=1,
            idempotency_key="seed:northstar-api:allow_plaintext_webhooks",
            valid_from=t_feb20,
            valid_to=None,
            recorded_at=t_feb20,
            embedding=emb[8],
            created_at=t_feb20,
            updated_at=t_feb20,
        ),
    ]
    session.add_all(memories)
    session.flush()

    ver_db_1 = MemoryVersion(
        id=_seed_uuid("version:db:1"),
        workspace_id=ws_id,
        memory_id=mem_db_id,
        version_number=1,
        subject="northstar-api",
        predicate="primary_database",
        structured_value={"engine": "MySQL", "version": "8.0", "deployment": "RDS"},
        statement="[SYNTHETIC] northstar-api uses MySQL 8.0 on AWS RDS as its primary database.",
        scope="service:northstar-api",
        context={"environment": "production", "synthetic": True},
        confidence=0.92,
        status=MemoryStatus.HISTORICAL.value,
        source_id=src_adr_mysql.id,
        valid_from=t0,
        valid_to=t_feb01,
        recorded_at=t_jan05,
        superseded_at=t_feb02,
        change_reason="initial_ingestion",
        embedding=emb[0],
    )
    ver_db_2 = MemoryVersion(
        id=_seed_uuid("version:db:2"),
        workspace_id=ws_id,
        memory_id=mem_db_id,
        version_number=2,
        subject="northstar-api",
        predicate="primary_database",
        structured_value={"engine": "PostgreSQL", "version": "16", "deployment": "RDS Multi-AZ"},
        statement=(
            "[SYNTHETIC] northstar-api uses PostgreSQL 16 on AWS RDS Multi-AZ "
            "as its primary database."
        ),
        scope="service:northstar-api",
        context={"environment": "production", "synthetic": True},
        confidence=0.96,
        status=MemoryStatus.ACTIVE.value,
        source_id=src_adr_pg.id,
        valid_from=t_feb01,
        valid_to=None,
        recorded_at=t_feb02,
        superseded_at=None,
        change_reason="adr_019_migration_cutover",
        embedding=emb[1],
    )
    ver_region = MemoryVersion(
        id=_seed_uuid("version:region:1"),
        workspace_id=ws_id,
        memory_id=mem_region_id,
        version_number=1,
        subject="northstar-api",
        predicate="cloud_region",
        structured_value={"provider": "aws", "region": "us-east-1"},
        statement="[SYNTHETIC] northstar-api production cluster runs in AWS us-east-1.",
        scope="service:northstar-api",
        context={"environment": "production", "synthetic": True},
        confidence=0.95,
        status=MemoryStatus.ACTIVE.value,
        source_id=src_infra_pr.id,
        valid_from=t_jan12,
        valid_to=None,
        recorded_at=t_jan12,
        superseded_at=None,
        change_reason="initial_ingestion",
        embedding=emb[2],
    )
    ver_auth = MemoryVersion(
        id=_seed_uuid("version:auth:1"),
        workspace_id=ws_id,
        memory_id=mem_auth_id,
        version_number=1,
        subject="northstar-auth",
        predicate="token_protocol",
        structured_value={"protocol": "OAuth 2.0 + OIDC", "jwt_ttl_minutes": 15},
        statement="[SYNTHETIC] northstar-auth issues 15-minute JWTs via OAuth 2.0 and OIDC.",
        scope="service:northstar-auth",
        context={"environment": "production", "synthetic": True},
        confidence=0.95,
        status=MemoryStatus.ACTIVE.value,
        source_id=src_infra_pr.id,
        valid_from=t_jan12,
        valid_to=None,
        recorded_at=t_jan12,
        superseded_at=None,
        change_reason="initial_ingestion",
        embedding=emb[3],
    )
    ver_sla_15 = MemoryVersion(
        id=_seed_uuid("version:sla15:1"),
        workspace_id=ws_id,
        memory_id=mem_sla_15_id,
        version_number=1,
        subject="sre-policy",
        predicate="sev1_response_sla_minutes",
        structured_value={"minutes": 15, "tier": "enterprise"},
        statement=(
            "[SYNTHETIC] Sev-1 production incidents require acknowledgement within 15 minutes."
        ),
        scope="team:sre",
        context={"policy": "incident-response", "synthetic": True},
        confidence=0.90,
        status=MemoryStatus.PENDING_REVIEW.value,
        source_id=src_sre_handbook.id,
        valid_from=t_feb10,
        valid_to=None,
        recorded_at=t_feb10,
        superseded_at=None,
        change_reason="flagged_by_conflicting_slack_sla",
        embedding=emb[4],
    )
    ver_sla_5 = MemoryVersion(
        id=_seed_uuid("version:sla5:1"),
        workspace_id=ws_id,
        memory_id=mem_sla_5_id,
        version_number=1,
        subject="sre-policy",
        predicate="sev1_response_sla_minutes",
        structured_value={"minutes": 5, "tier": "enterprise"},
        statement="[SYNTHETIC] Proposed Sev-1 acknowledgement SLA is 5 minutes per Slack message.",
        scope="team:sre",
        context={"policy": "incident-response", "synthetic": True},
        confidence=0.55,
        status=MemoryStatus.DISPUTED.value,
        source_id=src_slack_sla.id,
        valid_from=t_feb14,
        valid_to=None,
        recorded_at=t_feb14,
        superseded_at=None,
        change_reason="disputed_incoming_claim",
        embedding=emb[5],
    )
    ver_legacy = MemoryVersion(
        id=_seed_uuid("version:legacy:1"),
        workspace_id=ws_id,
        memory_id=mem_legacy_id,
        version_number=1,
        subject="legacy-billing",
        predicate="deployment_window",
        structured_value={"day": "Friday", "utc_hour": 18},
        statement=(
            "[SYNTHETIC] Legacy billing service deployed on Fridays at 18:00 UTC before retirement."
        ),
        scope="service:legacy-billing",
        context={"environment": "production", "synthetic": True},
        confidence=0.88,
        status=MemoryStatus.HISTORICAL.value,
        source_id=src_adr_mysql.id,
        valid_from=t0,
        valid_to=t_feb01,
        recorded_at=t_jan05,
        superseded_at=t_feb02,
        change_reason="service_retired",
        embedding=emb[6],
    )
    ver_cache = MemoryVersion(
        id=_seed_uuid("version:cache:1"),
        workspace_id=ws_id,
        memory_id=mem_cache_id,
        version_number=1,
        subject="northstar-cache",
        predicate="eviction_policy",
        structured_value={"policy": "noeviction"},
        statement=(
            "[SYNTHETIC] Redis session cache used noeviction prior to postmortem remediation."
        ),
        scope="service:northstar-cache",
        context={"environment": "production", "synthetic": True},
        confidence=0.80,
        status=MemoryStatus.INVALIDATED.value,
        source_id=src_sre_handbook.id,
        valid_from=t_jan05,
        valid_to=t_feb10,
        recorded_at=t_jan05,
        superseded_at=t_feb10,
        change_reason="invalidated_postmortem",
        embedding=emb[7],
    )
    ver_webhook = MemoryVersion(
        id=_seed_uuid("version:webhook:1"),
        workspace_id=ws_id,
        memory_id=mem_webhook_id,
        version_number=1,
        subject="northstar-api",
        predicate="allow_plaintext_webhooks",
        structured_value={"allowed": True},
        statement=(
            "[SYNTHETIC] Unverified transcript claim that plaintext HTTP webhooks are allowed."
        ),
        scope="service:northstar-api",
        context={"environment": "production", "synthetic": True},
        confidence=0.25,
        status=MemoryStatus.REJECTED.value,
        source_id=src_untrusted_note.id,
        valid_from=t_feb20,
        valid_to=None,
        recorded_at=t_feb20,
        superseded_at=None,
        change_reason="rejected_low_reliability_policy_violation",
        embedding=emb[8],
    )
    versions = [
        ver_db_1,
        ver_db_2,
        ver_region,
        ver_auth,
        ver_sla_15,
        ver_sla_5,
        ver_legacy,
        ver_cache,
        ver_webhook,
    ]
    session.add_all(versions)
    session.flush()

    # --- Relationships ------------------------------------------------------------------
    relationships = [
        MemoryRelationship(
            id=_seed_uuid("rel:auth-depends-db"),
            workspace_id=ws_id,
            source_memory_id=mem_auth_id,
            target_memory_id=mem_db_id,
            relationship_type=RelationshipType.DEPENDS_ON.value,
            confidence=0.95,
            description=(
                "[SYNTHETIC] Auth token issuance stores refresh sessions in primary_database."
            ),
            metadata_json={"synthetic": True},
            created_by_source_id=src_infra_pr.id,
            created_at=t_jan12,
            updated_at=t_jan12,
        ),
        MemoryRelationship(
            id=_seed_uuid("rel:db-supports-region"),
            workspace_id=ws_id,
            source_memory_id=mem_db_id,
            target_memory_id=mem_region_id,
            relationship_type=RelationshipType.SUPPORTS.value,
            confidence=0.92,
            description="[SYNTHETIC] RDS Multi-AZ primary database is co-located in AWS us-east-1.",
            metadata_json={"synthetic": True},
            created_by_source_id=src_adr_pg.id,
            created_at=t_feb02,
            updated_at=t_feb02,
        ),
        MemoryRelationship(
            id=_seed_uuid("rel:sla5-contradicts-sla15"),
            workspace_id=ws_id,
            source_memory_id=mem_sla_5_id,
            target_memory_id=mem_sla_15_id,
            relationship_type=RelationshipType.CONTRADICTS.value,
            confidence=0.91,
            description=(
                "[SYNTHETIC] Slack 5-minute Sev-1 SLA conflicts with SRE Handbook 15-minute SLA."
            ),
            metadata_json={"synthetic": True},
            created_by_source_id=src_slack_sla.id,
            created_at=t_feb14,
            updated_at=t_feb14,
        ),
        MemoryRelationship(
            id=_seed_uuid("rel:region-requires-sla"),
            workspace_id=ws_id,
            source_memory_id=mem_region_id,
            target_memory_id=mem_sla_15_id,
            relationship_type=RelationshipType.REQUIRES.value,
            confidence=0.89,
            description=(
                "[SYNTHETIC] Production region operations require an active Sev-1 SLA policy."
            ),
            metadata_json={"synthetic": True},
            created_by_source_id=src_sre_handbook.id,
            created_at=t_feb10,
            updated_at=t_feb10,
        ),
    ]
    session.add_all(relationships)

    # --- Conflicts & Resolution Events --------------------------------------------------
    conflict_sla = Conflict(
        id=_seed_uuid("conflict:sev1-sla"),
        workspace_id=ws_id,
        existing_memory_id=mem_sla_15_id,
        existing_version_id=ver_sla_15.id,
        incoming_memory_id=mem_sla_5_id,
        incoming_source_id=src_slack_sla.id,
        incoming_statement=(
            "[SYNTHETIC] Proposed Sev-1 acknowledgement SLA is 5 minutes per Slack message."
        ),
        incoming_value={"minutes": 5, "tier": "enterprise"},
        conflict_type=ConflictType.VALUE_CONTRADICTION.value,
        severity=ConflictSeverity.HIGH.value,
        status=ConflictStatus.UNDER_REVIEW.value,
        reason=(
            "[SYNTHETIC] Low-reliability Slack message (0.55) contradicts authoritative SRE "
            "Handbook (0.90) on sev1_response_sla_minutes."
        ),
        similarity_score=0.94,
        proposed_action=ResolutionAction.FLAG_FOR_REVIEW.value,
        detected_at=t_feb14,
    )
    session.add(conflict_sla)
    session.flush()

    resolution_events = [
        ResolutionEvent(
            id=_seed_uuid("event:db-v1-create"),
            workspace_id=ws_id,
            memory_id=mem_db_id,
            memory_version_id=ver_db_1.id,
            source_id=src_adr_mysql.id,
            action=ResolutionAction.CREATE.value,
            actor_type=ResolutionActorType.SEED.value,
            actor_id="seed:northstar",
            proposed_action=ResolutionAction.CREATE.value,
            validator_verdict="ACCEPTED",
            explanation=(
                "[SYNTHETIC] Initial MySQL 8.0 primary_database memory created from ADR-004."
            ),
            input_payload={"synthetic": True},
            decision_metadata={"version_number": 1},
            confidence_before=None,
            confidence_after=0.92,
            created_at=t_jan05,
        ),
        ResolutionEvent(
            id=_seed_uuid("event:db-v2-replace"),
            workspace_id=ws_id,
            memory_id=mem_db_id,
            memory_version_id=ver_db_2.id,
            source_id=src_adr_pg.id,
            action=ResolutionAction.REPLACE.value,
            actor_type=ResolutionActorType.SEED.value,
            actor_id="seed:northstar",
            proposed_action=ResolutionAction.REPLACE.value,
            validator_verdict="ACCEPTED",
            explanation=(
                "[SYNTHETIC] Closed v1 (MySQL 8.0) validity at 2026-02-01 and recorded v2 "
                "(PostgreSQL 16) from ADR-019 without deleting history."
            ),
            input_payload={"synthetic": True},
            decision_metadata={"closed_version": 1, "new_version": 2},
            confidence_before=0.92,
            confidence_after=0.96,
            created_at=t_feb02,
        ),
        ResolutionEvent(
            id=_seed_uuid("event:sla-flagged"),
            workspace_id=ws_id,
            memory_id=mem_sla_15_id,
            memory_version_id=ver_sla_15.id,
            conflict_id=conflict_sla.id,
            source_id=src_slack_sla.id,
            action=ResolutionAction.FLAG_FOR_REVIEW.value,
            actor_type=ResolutionActorType.VALIDATOR.value,
            actor_id="deterministic-validator",
            proposed_action=ResolutionAction.REPLACE.value,
            validator_verdict="DOWNGRADED_TO_REVIEW",
            explanation=(
                "[SYNTHETIC] Blocked auto-replacement of authoritative SRE Handbook SLA (0.90) "
                "by lower-reliability Slack claim (0.55); flagged for human review."
            ),
            input_payload={"synthetic": True},
            decision_metadata={"rule": "never_overwrite_trusted_with_weaker_evidence"},
            confidence_before=0.90,
            confidence_after=0.90,
            created_at=t_feb14,
        ),
        ResolutionEvent(
            id=_seed_uuid("event:webhook-rejected"),
            workspace_id=ws_id,
            memory_id=mem_webhook_id,
            memory_version_id=ver_webhook.id,
            source_id=src_untrusted_note.id,
            action=ResolutionAction.REJECT.value,
            actor_type=ResolutionActorType.VALIDATOR.value,
            actor_id="deterministic-validator",
            proposed_action=ResolutionAction.CREATE.value,
            validator_verdict="REJECTED",
            explanation=(
                "[SYNTHETIC] Rejected unverified plaintext webhook claim (reliability 0.25)."
            ),
            input_payload={"synthetic": True},
            decision_metadata={"rule": "minimum_source_reliability"},
            confidence_before=None,
            confidence_after=0.25,
            created_at=t_feb20,
        ),
    ]
    session.add_all(resolution_events)

    # --- Conversations & Messages -------------------------------------------------------
    conv_id = _seed_uuid("conversation:arch-review")
    conversation = Conversation(
        id=conv_id,
        workspace_id=ws_id,
        title="[SYNTHETIC] Architecture & Incident Policy Check",
        external_session_id="synthetic-session-001",
        model_name="gemini-2.5-flash",
        status=ConversationStatus.ACTIVE.value,
        metadata_json={"synthetic": True},
        created_at=t_feb20,
        updated_at=t_feb20,
    )
    session.add(conversation)
    session.flush()

    msg_1 = Message(
        id=_seed_uuid("message:arch-review:1"),
        workspace_id=ws_id,
        conversation_id=conv_id,
        sequence_number=1,
        role=MessageRole.USER.value,
        content="[SYNTHETIC] What database does northstar-api run on, and what is our Sev-1 SLA?",
        retrieved_memory_ids=[],
        decision_summary={"synthetic": True},
        created_at=t_feb20,
    )
    msg_2 = Message(
        id=_seed_uuid("message:arch-review:2"),
        workspace_id=ws_id,
        conversation_id=conv_id,
        sequence_number=2,
        role=MessageRole.ASSISTANT.value,
        content=(
            "[SYNTHETIC] northstar-api migrated to PostgreSQL 16 (RDS Multi-AZ) on 2026-02-01. "
            "The Sev-1 SLA is currently flagged for human review due to a conflict between the "
            "15-minute handbook policy and a 5-minute Slack proposal."
        ),
        retrieved_memory_ids=[str(mem_db_id), str(mem_sla_15_id)],
        decision_summary={"synthetic": True, "flagged_conflicts": [str(conflict_sla.id)]},
        created_at=t_feb20,
    )
    session.add_all([msg_1, msg_2])

    # --- Synthetic Inference Metrics & Benchmark Fixture --------------------------------
    metric_1 = InferenceMetric(
        id=_seed_uuid("metric:seed-sample-1"),
        workspace_id=ws_id,
        conversation_id=conv_id,
        message_id=msg_2.id,
        operation="synthetic_seed_placeholder",
        provider="synthetic",
        model_name="synthetic-seed-fixture",
        latency_ms=0.0,
        prompt_tokens=0,
        completion_tokens=0,
        total_tokens=0,
        success=True,
        metadata_json={"synthetic": True, "note": "Schema fixture only; not a real model run."},
        created_at=t_feb20,
    )
    session.add(metric_1)

    benchmark_1 = BenchmarkResult(
        id=_seed_uuid("benchmark:seed-fixture-1"),
        workspace_id=ws_id,
        run_name="[SYNTHETIC_SEED_FIXTURE] Phase 2 Schema Baseline Placeholder",
        system_variant="memorax",
        dataset_name="northstar-cloud-synthetic-v1",
        dataset_size=8,
        conflict_precision=None,
        conflict_recall=None,
        stale_memory_rate=None,
        answer_accuracy=None,
        avg_latency_ms=None,
        metrics_json={"synthetic": True, "evaluated": False},
        notes=(
            "[SYNTHETIC_SEED_FIXTURE] Placeholder row only; real benchmark runs happen in Phase 12."
        ),
        started_at=t_feb20,
        completed_at=t_feb20,
        created_at=t_feb20,
    )
    session.add(benchmark_1)

    session.commit()

    return SeedSummary(
        workspace_id=ws_id,
        workspace_slug=SEED_WORKSPACE_SLUG,
        created_workspace=True,
        sources=len(sources),
        memories=len(memories),
        memory_versions=len(versions),
        relationships=len(relationships),
        conflicts=1,
        resolution_events=len(resolution_events),
        conversations=1,
        messages=2,
        inference_metrics=1,
        benchmark_results=1,
    )


def main() -> None:
    settings = get_settings()
    engine = build_engine(settings, null_pool=True)
    factory = build_session_factory(engine)
    try:
        with factory() as session:
            summary = seed_synthetic_company_data(
                session, embedding_dimension=settings.embedding_dimension
            )
            print(
                f"Seed complete: workspace={summary.workspace_slug} "
                f"created={summary.created_workspace} "
                f"memories={summary.memories} versions={summary.memory_versions} "
                f"conflicts={summary.conflicts}"
            )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
