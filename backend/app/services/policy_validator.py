"""Deterministic context/temporal comparisons, conflict classification, and policy validator."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from app.models.conflict import ConflictSeverity, ConflictType, ResolutionAction
from app.models.memory import Memory
from app.models.memory_relationship import MemoryRelationship
from app.repositories.base import as_utc, as_utc_optional
from app.services.confidence import ConfidenceEstimate
from app.services.normalization import normalize_context, normalize_entity, normalize_predicate


class ContextRelation(StrEnum):
    SAME = "SAME"
    DIFFERENT = "DIFFERENT"
    REFINEMENT = "REFINEMENT"


class TemporalRelation(StrEnum):
    EXPLICIT_SUPERSESSION = "EXPLICIT_SUPERSESSION"
    HISTORICAL_NON_OVERLAPPING = "HISTORICAL_NON_OVERLAPPING"
    LATER_WITHOUT_SUPERSESSION = "LATER_WITHOUT_SUPERSESSION"
    OVERLAPPING = "OVERLAPPING"


@dataclass(frozen=True)
class IncomingFactInput:
    """Normalized representation of an incoming fact ready for conflict evaluation."""

    subject: str
    normalized_subject: str
    predicate: str
    normalized_predicate: str
    value: Any
    previous_value: Any
    statement: str
    context: dict[str, Any]
    scope: str | None
    valid_from: datetime | None
    valid_to: datetime | None
    evidence_quote: str
    evidence_grounded: bool
    event_type: str
    negated: bool
    is_uncertain: bool
    uncertainty_level: str
    confidence: float
    related_entities: list[str] = field(default_factory=list)
    dependencies: list[dict[str, Any]] = field(default_factory=list)

    def to_audit_dict(self) -> dict[str, Any]:
        return {
            "subject": self.subject,
            "normalized_subject": self.normalized_subject,
            "predicate": self.normalized_predicate,
            "value": self.value,
            "previous_value": self.previous_value,
            "statement": self.statement,
            "context": dict(self.context),
            "scope": self.scope,
            "valid_from": self.valid_from.isoformat() if self.valid_from else None,
            "valid_to": self.valid_to.isoformat() if self.valid_to else None,
            "evidence_quote": self.evidence_quote,
            "evidence_grounded": self.evidence_grounded,
            "event_type": self.event_type,
            "negated": self.negated,
            "is_uncertain": self.is_uncertain,
            "uncertainty_level": self.uncertainty_level,
        }


@dataclass(frozen=True)
class PolicyEvaluation:
    """Validated resolution decision produced by deterministic backend policies."""

    conflict_type: ConflictType
    severity: ConflictSeverity
    proposed_decision: ResolutionAction
    validated_decision: ResolutionAction
    validator_verdict: str
    applicable_rules: list[str]
    explanation: str
    context_relation: ContextRelation | None = None
    temporal_relation: TemporalRelation | None = None
    merged_value: Any = None
    merged_context: dict[str, Any] | None = None


def _clean_context(ctx: dict[str, Any] | None) -> dict[str, Any]:
    norm = normalize_context(ctx or {})
    norm.pop("synthetic", None)
    return norm


def _canonical_scalar(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip().lower()
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, dict):
        # Unwrap single-key {"value": ...} or {"version": ...} only if comparing scalar against dict
        return {str(k).lower(): _canonical_scalar(v) for k, v in sorted(value.items())}
    if isinstance(value, list):
        return [_canonical_scalar(v) for v in value]
    return value


def values_equivalent(val_a: Any, val_b: Any) -> bool:
    """Compare structured or scalar values after canonicalization."""
    ca = _canonical_scalar(val_a)
    cb = _canonical_scalar(val_b)
    if ca == cb:
        return True
    if isinstance(ca, dict) and len(ca) == 1 and not isinstance(cb, dict):
        return next(iter(ca.values())) == cb
    if isinstance(cb, dict) and len(cb) == 1 and not isinstance(ca, dict):
        return next(iter(cb.values())) == ca
    if isinstance(ca, (str, float)) and isinstance(cb, (str, float)):
        return str(ca) == str(cb)
    return False


def is_partial_dict_modification(incoming_val: Any, existing_val: Any) -> bool:
    """Return True if incoming adds fields or refines a subset of a structured dict."""
    if not isinstance(incoming_val, dict) or not isinstance(existing_val, dict):
        return False
    inc_keys = {str(k).lower(): v for k, v in incoming_val.items()}
    ext_keys = {str(k).lower(): v for k, v in existing_val.items()}
    if not inc_keys or not ext_keys:
        return False
    shared = set(inc_keys) & set(ext_keys)
    added = set(inc_keys) - set(ext_keys)
    # Adding new attributes while matching existing shared ones is a partial modification.
    if added and all(values_equivalent(inc_keys[k], ext_keys[k]) for k in shared):
        return True
    # Updating a strict subset of keys while keeping at least one core key equal.
    if shared and len(shared) < len(ext_keys):
        unchanged = [k for k in shared if values_equivalent(inc_keys[k], ext_keys[k])]
        changed = [k for k in shared if not values_equivalent(inc_keys[k], ext_keys[k])]
        if unchanged and changed:
            return True
    return False


def merge_structured_values(existing_val: Any, incoming_val: Any) -> Any:
    """Merge partial structured updates without discarding unchanged existing attributes."""
    if isinstance(existing_val, dict) and isinstance(incoming_val, dict):
        merged = dict(existing_val)
        merged.update(incoming_val)
        return merged
    return incoming_val


def compare_contexts(
    incoming_ctx: dict[str, Any],
    incoming_scope: str | None,
    existing_ctx: dict[str, Any],
    existing_scope: str | None,
) -> ContextRelation:
    """Deterministically compare context dicts and scopes."""
    inc_c = _clean_context(incoming_ctx)
    ext_c = _clean_context(existing_ctx)

    inc_scope = (incoming_scope or "global").strip().lower()
    ext_scope = (existing_scope or "global").strip().lower()

    shared_keys = set(inc_c) & set(ext_c)
    for key in shared_keys:
        if str(inc_c[key]).strip().lower() != str(ext_c[key]).strip().lower():
            return ContextRelation.DIFFERENT

    # Distinct explicit non-global scopes with no shared contradicting key
    if inc_scope != "global" and ext_scope != "global" and inc_scope != ext_scope:
        return ContextRelation.DIFFERENT

    # If one specifies a concrete scope (e.g. staging) while the other is global
    # with non-empty distinct context keys, check whether they conflict.
    if inc_c != ext_c:
        # One has extra qualifiers like region or environment when the other was empty/global
        if (not ext_c and inc_c) or (not inc_scope == "global" and ext_scope == "global"):
            if (
                inc_scope != ext_scope
                and "environment" in inc_c
                and inc_c["environment"] != "production"
            ):
                return ContextRelation.DIFFERENT
            return ContextRelation.REFINEMENT
        if not inc_c and ext_c:
            return ContextRelation.REFINEMENT
        return ContextRelation.DIFFERENT

    return ContextRelation.SAME


def compare_temporal_validity(
    *,
    incoming_valid_from: datetime | None,
    incoming_valid_to: datetime | None,
    existing_valid_from: datetime,
    existing_valid_to: datetime | None,
    event_type: str,
    previous_value: Any,
    existing_value: Any,
) -> TemporalRelation:
    """Compare bitemporal validity intervals without treating newer info as automatically right."""
    ext_from = as_utc(existing_valid_from)
    ext_to = as_utc_optional(existing_valid_to)
    inc_from = as_utc_optional(incoming_valid_from)
    inc_to = as_utc_optional(incoming_valid_to)

    if inc_to is not None and inc_to <= ext_from:
        return TemporalRelation.HISTORICAL_NON_OVERLAPPING

    if ext_to is not None and inc_from is not None and inc_from >= ext_to:
        return TemporalRelation.EXPLICIT_SUPERSESSION

    explicit_prev_match = (
        previous_value is not None and values_equivalent(previous_value, existing_value)
    )
    if event_type == "correction" or (
        explicit_prev_match and inc_from is not None and inc_from < ext_from
    ):
        return TemporalRelation.EXPLICIT_SUPERSESSION

    if event_type in ("migration", "deprecation") or explicit_prev_match:
        if inc_from is None or inc_from >= ext_from:
            return TemporalRelation.EXPLICIT_SUPERSESSION

    if inc_from is not None and inc_from > ext_from:
        if event_type == "update":
            return TemporalRelation.EXPLICIT_SUPERSESSION
        return TemporalRelation.LATER_WITHOUT_SUPERSESSION

    return TemporalRelation.OVERLAPPING


class PolicyValidator:
    """Deterministic validator enforcing memory integrity & safety invariants."""

    def __init__(
        self,
        *,
        trusted_memory_threshold: float = 0.75,
        verified_source_threshold: float = 0.65,
    ) -> None:
        self.trusted_memory_threshold = trusted_memory_threshold
        self.verified_source_threshold = verified_source_threshold

    def evaluate(
        self,
        *,
        fact: IncomingFactInput,
        source_reliability: float,
        confidence_estimate: ConfidenceEstimate,
        primary_existing: Memory | None,
        existing_source_reliability: float | None,
        existing_dependents: list[MemoryRelationship],
        llm_proposed_action: ResolutionAction | None = None,
        llm_conflict_type: ConflictType | None = None,
        llm_severity: ConflictSeverity | None = None,
    ) -> PolicyEvaluation:
        rules: list[str] = []

        # Case 1: No matching entity+predicate candidate in workspace
        if primary_existing is None:
            return self._evaluate_standalone(
                fact=fact,
                source_reliability=source_reliability,
                confidence_estimate=confidence_estimate,
                llm_proposed_action=llm_proposed_action,
                rules=rules,
            )

        # Case 2: Existing matching memory found -> run deterministic comparisons
        ctx_rel = compare_contexts(
            fact.context,
            fact.scope,
            primary_existing.context,
            primary_existing.scope,
        )
        tmp_rel = compare_temporal_validity(
            incoming_valid_from=fact.valid_from,
            incoming_valid_to=fact.valid_to,
            existing_valid_from=primary_existing.valid_from,
            existing_valid_to=primary_existing.valid_to,
            event_type=fact.event_type,
            previous_value=fact.previous_value,
            existing_value=primary_existing.structured_value,
        )
        same_value = values_equivalent(fact.value, primary_existing.structured_value)
        is_partial = (
            not same_value
            and (
                is_partial_dict_modification(fact.value, primary_existing.structured_value)
                or (
                    ctx_rel == ContextRelation.REFINEMENT
                    and fact.event_type == "update"
                )
            )
        )
        has_dependents = any(
            rel.target_memory_id == primary_existing.id
            and rel.relationship_type in ("DEPENDS_ON", "REQUIRES", "SUPPORTS")
            for rel in existing_dependents
        )

        conflict_type = self._classify_conflict(
            fact=fact,
            source_reliability=source_reliability,
            primary_existing=primary_existing,
            ctx_rel=ctx_rel,
            tmp_rel=tmp_rel,
            same_value=same_value,
            is_partial=is_partial,
            has_dependents=has_dependents,
            llm_conflict_type=llm_conflict_type,
        )

        severity = llm_severity or self._derive_severity(conflict_type, has_dependents)
        proposed = llm_proposed_action or self._default_proposal(
            conflict_type=conflict_type,
            fact=fact,
            ctx_rel=ctx_rel,
            tmp_rel=tmp_rel,
            same_value=same_value,
            is_partial=is_partial,
        )

        existing_trust = float(primary_existing.confidence)
        existing_src_rel = (
            float(existing_source_reliability)
            if existing_source_reliability is not None
            else existing_trust
        )

        # Policy Rules Enforcement
        # R4: Never reject a claim solely because it comes from a low-reliability source.
        if (
            proposed == ResolutionAction.REJECT
            and source_reliability < self.verified_source_threshold
            and fact.evidence_grounded
            and not _is_impossible_temporal(fact)
        ):
            rules.append("R4_NO_REJECT_SOLELY_FOR_LOW_RELIABILITY")
            return PolicyEvaluation(
                conflict_type=conflict_type,
                severity=severity,
                proposed_decision=proposed,
                validated_decision=ResolutionAction.FLAG_FOR_REVIEW,
                validator_verdict="DOWNGRADED_TO_REVIEW",
                applicable_rules=rules,
                explanation=(
                    "Claim from lower-reliability source was not auto-rejected; flagged for "
                    "human review."
                ),
                context_relation=ctx_rel,
                temporal_relation=tmp_rel,
            )

        # R5: Exact duplicate information -> idempotent MERGE
        if conflict_type == ConflictType.DUPLICATE_INFORMATION and not fact.negated:
            rules.append("R5_DUPLICATE_IDEMPOTENT_MERGE")
            verdict = "APPROVED" if proposed == ResolutionAction.MERGE else "OVERRIDDEN"
            return PolicyEvaluation(
                conflict_type=ConflictType.DUPLICATE_INFORMATION,
                severity=ConflictSeverity.LOW,
                proposed_decision=proposed,
                validated_decision=ResolutionAction.MERGE,
                validator_verdict=verdict,
                applicable_rules=rules,
                explanation=(
                    "Incoming fact matches an existing active memory; merged provenance "
                    "idempotently."
                ),
                context_relation=ctx_rel,
                temporal_relation=tmp_rel,
            )

        # R6: Contextual difference or historical non-overlapping interval -> COEXIST
        if conflict_type == ConflictType.CONTEXTUAL_DIFFERENCE or (
            tmp_rel == TemporalRelation.HISTORICAL_NON_OVERLAPPING
            and not fact.is_uncertain
        ):
            rules.append("R6_DIFFERENT_CONTEXT_COEXIST")
            verdict = "APPROVED" if proposed == ResolutionAction.COEXIST else "OVERRIDDEN"
            return PolicyEvaluation(
                conflict_type=ConflictType.CONTEXTUAL_DIFFERENCE,
                severity=ConflictSeverity.LOW,
                proposed_decision=proposed,
                validated_decision=ResolutionAction.COEXIST,
                validator_verdict=verdict,
                applicable_rules=rules,
                explanation=(
                    "Fact applies to a different context/scope or non-overlapping historical "
                    "window; stored to coexist alongside existing memory."
                ),
                context_relation=ctx_rel,
                temporal_relation=tmp_rel,
            )

        # R2: Ambiguous / unknown / speculative cases must be flagged for review
        if (
            conflict_type == ConflictType.AMBIGUOUS_INFORMATION
            or fact.is_uncertain
            or (isinstance(fact.value, str) and fact.value.strip().lower() == "unknown")
        ):
            rules.append("R2_AMBIGUOUS_REQUIRES_REVIEW")
            if existing_trust >= self.trusted_memory_threshold:
                rules.append("R1_NO_OVERWRITE_TRUSTED_WITH_UNCERTAIN")
            verdict = (
                "APPROVED"
                if proposed == ResolutionAction.FLAG_FOR_REVIEW
                else "DOWNGRADED_TO_REVIEW"
            )
            return PolicyEvaluation(
                conflict_type=ConflictType.AMBIGUOUS_INFORMATION,
                severity=ConflictSeverity.MEDIUM,
                proposed_decision=proposed,
                validated_decision=ResolutionAction.FLAG_FOR_REVIEW,
                validator_verdict=verdict,
                applicable_rules=rules,
                explanation=(
                    "Ambiguous or uncertain incoming claim cannot alter active memory; "
                    "flagged for human review."
                ),
                context_relation=ctx_rel,
                temporal_relation=tmp_rel,
            )

        # R10: Ungrounded / impossible / fabricated negation against authoritative memory -> REJECT
        if (
            proposed == ResolutionAction.REJECT
            and (not fact.evidence_grounded or _is_impossible_temporal(fact))
            and existing_trust >= self.trusted_memory_threshold
        ):
            rules.append("R10_UNGROUNDED_CLAIM_REJECT")
            return PolicyEvaluation(
                conflict_type=conflict_type,
                severity=severity,
                proposed_decision=proposed,
                validated_decision=ResolutionAction.REJECT,
                validator_verdict="APPROVED",
                applicable_rules=rules,
                explanation=(
                    "Rejected ungrounded or temporally invalid claim conflicting with verified "
                    "memory."
                ),
                context_relation=ctx_rel,
                temporal_relation=tmp_rel,
            )

        # R1: Never overwrite trusted/verified memory with weaker/unverified evidence
        is_weaker_source = source_reliability < self.verified_source_threshold or (
            existing_trust >= self.trusted_memory_threshold
            and source_reliability < existing_src_rel - 0.15
        )
        if is_weaker_source or not fact.evidence_grounded:
            rules.append("R1_NO_OVERWRITE_TRUSTED_WITH_UNCERTAIN")
            if conflict_type == ConflictType.DEPENDENCY_INCONSISTENCY:
                rules.append("R9_DEPENDENCY_IMPACT_CHECK")
            verdict = (
                "APPROVED"
                if proposed == ResolutionAction.FLAG_FOR_REVIEW
                else "DOWNGRADED_TO_REVIEW"
            )
            return PolicyEvaluation(
                conflict_type=(
                    ConflictType.UNVERIFIED_SOURCE_CONFLICT
                    if conflict_type != ConflictType.DEPENDENCY_INCONSISTENCY
                    else ConflictType.DEPENDENCY_INCONSISTENCY
                ),
                severity=ConflictSeverity.HIGH,
                proposed_decision=proposed,
                validated_decision=ResolutionAction.FLAG_FOR_REVIEW,
                validator_verdict=verdict,
                applicable_rules=rules,
                explanation=(
                    "Trusted active memory cannot be overwritten by lower-reliability or "
                    "ungrounded evidence; flagged for human review."
                ),
                context_relation=ctx_rel,
                temporal_relation=tmp_rel,
            )

        # R9: Dependency inconsistency with verified change -> flag if negation/contradiction
        if has_dependents and (fact.negated or conflict_type == ConflictType.DIRECT_CONTRADICTION):
            rules.append("R9_DEPENDENCY_IMPACT_CHECK")
            rules.append("R3_DIRECT_CONTRADICTION_REQUIRES_REVIEW")
            return PolicyEvaluation(
                conflict_type=ConflictType.DEPENDENCY_INCONSISTENCY,
                severity=ConflictSeverity.HIGH,
                proposed_decision=proposed,
                validated_decision=ResolutionAction.FLAG_FOR_REVIEW,
                validator_verdict=(
                    "APPROVED"
                    if proposed == ResolutionAction.FLAG_FOR_REVIEW
                    else "DOWNGRADED_TO_REVIEW"
                ),
                applicable_rules=rules,
                explanation=(
                    "Conflicting change affects a memory with active downstream dependencies; "
                    "flagged for human review."
                ),
                context_relation=ctx_rel,
                temporal_relation=tmp_rel,
            )

        # R8: Verified partial modification -> MODIFY
        if conflict_type == ConflictType.PARTIAL_MODIFICATION:
            rules.append("R8_VERIFIED_PARTIAL_MODIFICATION_MODIFY")
            if has_dependents:
                rules.append("R9_DEPENDENCY_IMPACT_CHECK")
            merged_val = merge_structured_values(primary_existing.structured_value, fact.value)
            merged_ctx = {**dict(primary_existing.context), **dict(fact.context)}
            return PolicyEvaluation(
                conflict_type=ConflictType.PARTIAL_MODIFICATION,
                severity=ConflictSeverity.LOW,
                proposed_decision=proposed,
                validated_decision=ResolutionAction.MODIFY,
                validator_verdict=(
                    "APPROVED" if proposed == ResolutionAction.MODIFY else "OVERRIDDEN"
                ),
                applicable_rules=rules,
                explanation=(
                    "Verified partial update merges new attributes while preserving previous "
                    "version history."
                ),
                context_relation=ctx_rel,
                temporal_relation=tmp_rel,
                merged_value=merged_val,
                merged_context=merged_ctx,
            )

        # R7: Verified temporal supersession -> REPLACE
        if conflict_type == ConflictType.TEMPORAL_SUPERSESSION:
            rules.append("R7_VERIFIED_TEMPORAL_SUPERSESSION_REPLACE")
            if has_dependents:
                rules.append("R9_DEPENDENCY_IMPACT_CHECK")
            return PolicyEvaluation(
                conflict_type=ConflictType.TEMPORAL_SUPERSESSION,
                severity=ConflictSeverity.MEDIUM if has_dependents else ConflictSeverity.LOW,
                proposed_decision=proposed,
                validated_decision=ResolutionAction.REPLACE,
                validator_verdict=(
                    "APPROVED" if proposed == ResolutionAction.REPLACE else "OVERRIDDEN"
                ),
                applicable_rules=rules,
                explanation=(
                    "Verified temporal supersession/migration closes previous version "
                    "historically and activates the new value."
                ),
                context_relation=ctx_rel,
                temporal_relation=tmp_rel,
            )

        # R3: Direct contradiction (even with newer timestamp) requires human review
        rules.append("R3_DIRECT_CONTRADICTION_REQUIRES_REVIEW")
        if tmp_rel == TemporalRelation.LATER_WITHOUT_SUPERSESSION:
            rules.append("R3B_NEWER_NOT_AUTOMATICALLY_CORRECT")
        return PolicyEvaluation(
            conflict_type=ConflictType.DIRECT_CONTRADICTION,
            severity=ConflictSeverity.HIGH,
            proposed_decision=proposed,
            validated_decision=ResolutionAction.FLAG_FOR_REVIEW,
            validator_verdict=(
                "APPROVED"
                if proposed == ResolutionAction.FLAG_FOR_REVIEW
                else "DOWNGRADED_TO_REVIEW"
            ),
            applicable_rules=rules,
            explanation=(
                "Direct contradiction detected without verified migration/supersession; "
                "flagged for human review."
            ),
            context_relation=ctx_rel,
            temporal_relation=tmp_rel,
        )

    def _evaluate_standalone(
        self,
        *,
        fact: IncomingFactInput,
        source_reliability: float,
        confidence_estimate: ConfidenceEstimate,
        llm_proposed_action: ResolutionAction | None,
        rules: list[str],
    ) -> PolicyEvaluation:
        proposed = llm_proposed_action or ResolutionAction.CREATE

        if _is_impossible_temporal(fact):
            rules.append("R10_IMPOSSIBLE_TEMPORAL_REJECT")
            return PolicyEvaluation(
                conflict_type=ConflictType.NONE,
                severity=ConflictSeverity.MEDIUM,
                proposed_decision=proposed,
                validated_decision=ResolutionAction.REJECT,
                validator_verdict="OVERRIDDEN",
                applicable_rules=rules,
                explanation="Rejected fact with invalid temporal interval (valid_to < valid_from).",
            )

        if not fact.evidence_grounded and fact.confidence < 0.35 and fact.negated:
            rules.append("R10_UNGROUNDED_NEGATION_REJECT")
            return PolicyEvaluation(
                conflict_type=ConflictType.NONE,
                severity=ConflictSeverity.LOW,
                proposed_decision=proposed,
                validated_decision=ResolutionAction.REJECT,
                validator_verdict=(
                    "APPROVED" if proposed == ResolutionAction.REJECT else "OVERRIDDEN"
                ),
                applicable_rules=rules,
                explanation="Rejected ungrounded low-confidence negation with no matching memory.",
            )

        is_unknown_val = isinstance(fact.value, str) and fact.value.strip().lower() == "unknown"
        if fact.is_uncertain or is_unknown_val:
            rules.append("R2_AMBIGUOUS_REQUIRES_REVIEW")
            return PolicyEvaluation(
                conflict_type=ConflictType.AMBIGUOUS_INFORMATION,
                severity=ConflictSeverity.LOW,
                proposed_decision=proposed,
                validated_decision=ResolutionAction.FLAG_FOR_REVIEW,
                validator_verdict=(
                    "APPROVED"
                    if proposed == ResolutionAction.FLAG_FOR_REVIEW
                    else "DOWNGRADED_TO_REVIEW"
                ),
                applicable_rules=rules,
                explanation="Uncertain or unknown new fact stored as PENDING_REVIEW.",
            )

        # Do not reject solely for low reliability -> flag for review if below threshold
        if source_reliability < self.verified_source_threshold:
            rules.append("R4_NO_REJECT_SOLELY_FOR_LOW_RELIABILITY")
            rules.append("R1B_LOW_RELIABILITY_REQUIRES_REVIEW")
            return PolicyEvaluation(
                conflict_type=ConflictType.UNVERIFIED_SOURCE_CONFLICT,
                severity=ConflictSeverity.LOW,
                proposed_decision=proposed,
                validated_decision=ResolutionAction.FLAG_FOR_REVIEW,
                validator_verdict=(
                    "APPROVED"
                    if proposed == ResolutionAction.FLAG_FOR_REVIEW
                    else "DOWNGRADED_TO_REVIEW"
                ),
                applicable_rules=rules,
                explanation=(
                    "New fact from lower-reliability source is not rejected; flagged as "
                    "PENDING_REVIEW."
                ),
            )

        if proposed == ResolutionAction.REJECT and confidence_estimate.score >= 0.6:
            rules.append("R4_NO_REJECT_WITHOUT_POLICY_GROUNDS")
            return PolicyEvaluation(
                conflict_type=ConflictType.NONE,
                severity=ConflictSeverity.LOW,
                proposed_decision=proposed,
                validated_decision=ResolutionAction.CREATE,
                validator_verdict="OVERRIDDEN",
                applicable_rules=rules,
                explanation="Created verified new memory.",
            )

        rules.append("R11_CLEAN_NEW_FACT_CREATE")
        return PolicyEvaluation(
            conflict_type=ConflictType.NONE,
            severity=ConflictSeverity.LOW,
            proposed_decision=proposed,
            validated_decision=ResolutionAction.CREATE,
            validator_verdict="APPROVED" if proposed == ResolutionAction.CREATE else "OVERRIDDEN",
            applicable_rules=rules,
            explanation="Clean new verified fact; created active memory v1.",
        )

    def _classify_conflict(
        self,
        *,
        fact: IncomingFactInput,
        source_reliability: float,
        primary_existing: Memory,
        ctx_rel: ContextRelation,
        tmp_rel: TemporalRelation,
        same_value: bool,
        is_partial: bool,
        has_dependents: bool,
        llm_conflict_type: ConflictType | None,
    ) -> ConflictType:
        if (
            fact.is_uncertain
            or fact.event_type in ("question", "speculation", "unknown")
            or (isinstance(fact.value, str) and fact.value.strip().lower() == "unknown")
        ):
            return ConflictType.AMBIGUOUS_INFORMATION

        if same_value and ctx_rel == ContextRelation.SAME and not fact.negated:
            return ConflictType.DUPLICATE_INFORMATION

        if ctx_rel == ContextRelation.DIFFERENT:
            return ConflictType.CONTEXTUAL_DIFFERENCE

        if tmp_rel == TemporalRelation.HISTORICAL_NON_OVERLAPPING:
            return ConflictType.CONTEXTUAL_DIFFERENCE

        if has_dependents and (
            fact.negated or llm_conflict_type == ConflictType.DEPENDENCY_INCONSISTENCY
        ):
            return ConflictType.DEPENDENCY_INCONSISTENCY

        if is_partial:
            return ConflictType.PARTIAL_MODIFICATION

        if tmp_rel == TemporalRelation.EXPLICIT_SUPERSESSION and not fact.negated:
            return ConflictType.TEMPORAL_SUPERSESSION

        if source_reliability < self.verified_source_threshold or not fact.evidence_grounded:
            return ConflictType.UNVERIFIED_SOURCE_CONFLICT

        if has_dependents and llm_conflict_type == ConflictType.DEPENDENCY_INCONSISTENCY:
            return ConflictType.DEPENDENCY_INCONSISTENCY

        return ConflictType.DIRECT_CONTRADICTION

    @staticmethod
    def _derive_severity(conflict_type: ConflictType, has_dependents: bool) -> ConflictSeverity:
        if conflict_type in (
            ConflictType.DIRECT_CONTRADICTION,
            ConflictType.DEPENDENCY_INCONSISTENCY,
            ConflictType.UNVERIFIED_SOURCE_CONFLICT,
        ):
            return ConflictSeverity.CRITICAL if has_dependents else ConflictSeverity.HIGH
        if conflict_type == ConflictType.AMBIGUOUS_INFORMATION:
            return ConflictSeverity.MEDIUM
        return ConflictSeverity.LOW

    @staticmethod
    def _default_proposal(
        *,
        conflict_type: ConflictType,
        fact: IncomingFactInput,
        ctx_rel: ContextRelation,
        tmp_rel: TemporalRelation,
        same_value: bool,
        is_partial: bool,
    ) -> ResolutionAction:
        if conflict_type == ConflictType.DUPLICATE_INFORMATION and not fact.negated:
            return ResolutionAction.MERGE
        if conflict_type == ConflictType.CONTEXTUAL_DIFFERENCE:
            return ResolutionAction.COEXIST
        if conflict_type == ConflictType.PARTIAL_MODIFICATION and is_partial:
            return ResolutionAction.MODIFY
        if conflict_type == ConflictType.TEMPORAL_SUPERSESSION:
            return ResolutionAction.REPLACE
        if conflict_type in (
            ConflictType.DIRECT_CONTRADICTION,
            ConflictType.AMBIGUOUS_INFORMATION,
            ConflictType.UNVERIFIED_SOURCE_CONFLICT,
            ConflictType.DEPENDENCY_INCONSISTENCY,
        ):
            return ResolutionAction.FLAG_FOR_REVIEW
        if same_value and ctx_rel == ContextRelation.SAME:
            return ResolutionAction.MERGE
        if tmp_rel == TemporalRelation.EXPLICIT_SUPERSESSION:
            return ResolutionAction.REPLACE
        return ResolutionAction.CREATE


def _is_impossible_temporal(fact: IncomingFactInput) -> bool:
    return (
        fact.valid_from is not None
        and fact.valid_to is not None
        and fact.valid_to < fact.valid_from
    )


def build_incoming_fact_from_structured(
    *,
    subject: str,
    predicate: str,
    value: Any,
    statement: str,
    previous_value: Any = None,
    context: dict[str, Any] | None = None,
    scope: str | None = None,
    valid_from: datetime | None = None,
    valid_to: datetime | None = None,
    evidence_quote: str | None = None,
    evidence_grounded: bool = True,
    event_type: str = "assertion",
    negated: bool = False,
    is_uncertain: bool = False,
    uncertainty_level: str = "certain",
    confidence: float = 0.85,
    related_entities: list[str] | None = None,
    dependencies: list[dict[str, Any]] | None = None,
) -> IncomingFactInput:
    """Normalize a caller-supplied structured fact into an ``IncomingFactInput``."""
    return IncomingFactInput(
        subject=subject,
        normalized_subject=normalize_entity(subject),
        predicate=predicate,
        normalized_predicate=normalize_predicate(predicate),
        value=value,
        previous_value=previous_value,
        statement=statement,
        context=normalize_context(context or {}),
        scope=scope,
        valid_from=as_utc_optional(valid_from),
        valid_to=as_utc_optional(valid_to),
        evidence_quote=(evidence_quote or statement).strip(),
        evidence_grounded=evidence_grounded,
        event_type=event_type,
        negated=negated,
        is_uncertain=is_uncertain,
        uncertainty_level=uncertainty_level,
        confidence=confidence,
        related_entities=[normalize_entity(e) for e in (related_entities or [])],
        dependencies=list(dependencies or []),
    )
