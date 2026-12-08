"""Transparent, configurable heuristic confidence scoring engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from app.schemas.extraction import UncertaintyDetails


@dataclass(frozen=True)
class ConfidenceWeights:
    """Configurable component weights (normalized to sum to 1.0)."""

    source_reliability: float = 0.30
    supporting_evidence: float = 0.20
    context_certainty: float = 0.15
    temporal_certainty: float = 0.15
    semantic_assessment: float = 0.20

    def as_dict(self) -> dict[str, float]:
        total = (
            self.source_reliability
            + self.supporting_evidence
            + self.context_certainty
            + self.temporal_certainty
            + self.semantic_assessment
        ) or 1.0
        return {
            "source_reliability": round(self.source_reliability / total, 4),
            "supporting_evidence": round(self.supporting_evidence / total, 4),
            "context_certainty": round(self.context_certainty / total, 4),
            "temporal_certainty": round(self.temporal_certainty / total, 4),
            "semantic_assessment": round(self.semantic_assessment / total, 4),
        }


@dataclass(frozen=True)
class ConfidenceEstimate:
    """Transparent heuristic confidence output (explicitly NOT a calibrated probability)."""

    score: float
    components: dict[str, float]
    weights: dict[str, float]
    supporting_factors: list[str] = field(default_factory=list)
    penalties: list[str] = field(default_factory=list)
    is_calibrated_probability: Literal[False] = False
    scoring_note: str = (
        "Heuristic weighted evidence score in [0, 1]; not a calibrated probability."
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "is_calibrated_probability": self.is_calibrated_probability,
            "scoring_note": self.scoring_note,
            "components": dict(self.components),
            "weights": dict(self.weights),
            "supporting_factors": list(self.supporting_factors),
            "penalties": list(self.penalties),
        }


_UNCERTAINTY_MULTIPLIERS: dict[str, float] = {
    "certain": 1.0,
    "probable": 0.85,
    "uncertain": 0.55,
    "ambiguous": 0.45,
    "speculative": 0.35,
    "unknown": 0.40,
}


class ConfidenceEngine:
    """Computes transparent heuristic confidence scores from provenance and signal certainty."""

    def __init__(self, weights: ConfidenceWeights | None = None) -> None:
        self._weights = weights or ConfidenceWeights()

    def estimate(
        self,
        *,
        source_reliability: float,
        evidence_grounded: bool,
        evidence_quote: str,
        context: dict[str, Any],
        scope: str | None,
        valid_from: datetime | None,
        valid_to: datetime | None,
        raw_confidence: float,
        uncertainty: UncertaintyDetails,
        value: Any,
        corroborating_count: int = 0,
        conflicting_count: int = 0,
        semantic_adjustment: float | None = None,
    ) -> ConfidenceEstimate:
        supporting_factors: list[str] = []
        penalties: list[str] = []

        # 1. Source reliability
        src_score = max(0.0, min(1.0, float(source_reliability)))
        if src_score >= 0.8:
            supporting_factors.append(f"high_source_reliability ({src_score:.2f})")
        elif src_score < 0.6:
            penalties.append(f"low_source_reliability ({src_score:.2f})")

        # 2. Supporting evidence
        ev_score = 0.25
        if evidence_grounded:
            ev_score += 0.45
            supporting_factors.append("evidence_quote_grounded_in_input")
        elif evidence_quote.strip():
            ev_score += 0.15
            penalties.append("evidence_quote_not_verbatim_grounded")
        else:
            penalties.append("missing_evidence_quote")

        if corroborating_count > 0:
            ev_score += min(0.30, 0.15 * corroborating_count)
            supporting_factors.append(f"corroborated_by_{corroborating_count}_existing_memory")
        if conflicting_count > 0:
            ev_score -= min(0.25, 0.15 * conflicting_count)
            penalties.append(f"conflicts_with_{conflicting_count}_existing_memory")
        ev_score = max(0.0, min(1.0, ev_score))

        # 3. Context certainty
        if uncertainty.is_uncertain and uncertainty.level in ("ambiguous", "unknown"):
            ctx_score = 0.35
            penalties.append("ambiguous_context_or_scope")
        elif context or (scope and scope != "global"):
            ctx_score = 0.95
            supporting_factors.append("explicit_context_or_scope")
        else:
            ctx_score = 0.70

        # 4. Temporal certainty
        if valid_from is not None:
            if valid_to is not None and valid_to < valid_from:
                tmp_score = 0.10
                penalties.append("invalid_temporal_interval")
            else:
                tmp_score = 0.95
                supporting_factors.append("explicit_valid_from_timestamp")
        elif uncertainty.is_uncertain or uncertainty.level == "speculative":
            tmp_score = 0.35
            penalties.append("uncertain_temporal_validity")
        else:
            tmp_score = 0.65

        # 5. Semantic assessment
        base_sem = max(0.0, min(1.0, float(raw_confidence)))
        if semantic_adjustment is not None:
            base_sem = (base_sem + max(0.0, min(1.0, float(semantic_adjustment)))) / 2.0
        multiplier = _UNCERTAINTY_MULTIPLIERS.get(uncertainty.level, 0.5)
        sem_score = base_sem * multiplier
        if uncertainty.is_uncertain:
            sem_score = min(sem_score, 0.65)
            penalties.append(f"explicit_uncertainty ({uncertainty.level})")
        if isinstance(value, str) and value.strip().lower() == "unknown":
            sem_score = min(sem_score, 0.35)
            penalties.append("unknown_value_preserved")
        sem_score = max(0.0, min(1.0, sem_score))

        weights = self._weights.as_dict()
        components = {
            "source_reliability": round(src_score, 4),
            "supporting_evidence": round(ev_score, 4),
            "context_certainty": round(ctx_score, 4),
            "temporal_certainty": round(tmp_score, 4),
            "semantic_assessment": round(sem_score, 4),
        }
        weighted = sum(components[k] * weights[k] for k in weights)
        return ConfidenceEstimate(
            score=round(max(0.0, min(1.0, weighted)), 4),
            components=components,
            weights=weights,
            supporting_factors=supporting_factors,
            penalties=penalties,
        )
