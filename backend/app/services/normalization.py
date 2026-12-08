"""Deterministic entity, predicate, context, and temporal normalization helpers."""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, date, datetime
from typing import Any

_UNKNOWN_MARKERS = frozenset({"", "unknown", "unspecified", "none", "null", "n/a", "na"})

_LEADING_ARTICLES = ("the ", "our ", "an ", "a ")

_TOKEN_EXPANSIONS: dict[str, str] = {
    "prod": "production",
    "stg": "staging",
    "dev": "development",
    "k8s": "kubernetes",
}

_PREDICATE_ALIASES: dict[str, str] = {
    "db": "primary_database",
    "database": "primary_database",
    "primary_db": "primary_database",
    "database_engine": "primary_database",
    "uses_database": "primary_database",
    "runs_on_database": "primary_database",
    "python": "python_version",
    "python_runtime": "python_version",
    "runs_python": "python_version",
    "uses_python": "python_version",
    "uses_python_version": "python_version",
    "uses_language_version": "python_version",
    "runs_python_version": "python_version",
    "python_release": "python_version",
    "language_version": "python_version",
    "primary_residence": "residence",
    "lives_in": "residence",
    "current_residence": "residence",
    "home_city": "residence",
    "location": "residence",
    "region": "cloud_region",
    "aws_region": "cloud_region",
    "hosting_region": "cloud_region",
    "deployed_region": "cloud_region",
    "sev1_sla": "sev1_response_sla_minutes",
    "sev1_response_time": "sev1_response_sla_minutes",
    "sev1_response_sla": "sev1_response_sla_minutes",
    "auth_protocol": "token_protocol",
    "authentication_protocol": "token_protocol",
    "deploy_window": "deployment_window",
    "deployment_schedule": "deployment_window",
}

_CAMEL_BOUNDARY_RE = re.compile(r"([a-z0-9])([A-Z])")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_WHITESPACE_RE = re.compile(r"\s+")


def is_unknown_marker(value: Any) -> bool:
    """Return True if ``value`` represents an absent or unknown marker."""
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip().lower() in _UNKNOWN_MARKERS
    return False


def to_snake_case(raw: str) -> str:
    """Convert arbitrary text into a canonical lowercase snake_case identifier."""
    ascii_text = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode("ascii")
    split_camel = _CAMEL_BOUNDARY_RE.sub(r"\1_\2", ascii_text.strip())
    lowered = _NON_ALNUM_RE.sub("_", split_camel.lower()).strip("_")
    return re.sub(r"_+", "_", lowered)


def normalize_entity(raw: str) -> str:
    """Normalize an entity/subject name into a canonical snake_case identifier."""
    cleaned = _WHITESPACE_RE.sub(" ", raw.strip())
    lowered = cleaned.lower()
    for article in _LEADING_ARTICLES:
        if lowered.startswith(article):
            cleaned = cleaned[len(article) :]
            break

    snake = to_snake_case(cleaned)
    if not snake:
        return "unknown"
    tokens = [_TOKEN_EXPANSIONS.get(tok, tok) for tok in snake.split("_") if tok]
    return "_".join(tokens) or "unknown"


def normalize_predicate(raw: str) -> str:
    """Normalize a predicate/attribute into a canonical snake_case key."""
    snake = to_snake_case(raw)
    if not snake:
        return "unknown"
    return _PREDICATE_ALIASES.get(snake, snake)


def normalize_context(raw_context: dict[str, Any] | str | None) -> dict[str, Any]:
    """Normalize structured context without inventing absent fields."""
    if raw_context is None:
        return {}
    if isinstance(raw_context, str):
        cleaned = raw_context.strip()
        if is_unknown_marker(cleaned):
            return {}
        return {"environment": to_snake_case(cleaned) or cleaned.lower()}

    normalized: dict[str, Any] = {}
    for key, val in raw_context.items():
        if is_unknown_marker(val):
            continue
        norm_key = to_snake_case(str(key))
        if not norm_key:
            continue
        if isinstance(val, str):
            norm_val = val.strip()
            if norm_key in {"environment", "env", "tier", "region", "service", "team"}:
                norm_key = "environment" if norm_key == "env" else norm_key
                norm_val = to_snake_case(norm_val) if norm_key != "region" else norm_val.lower()
            normalized[norm_key] = norm_val
        else:
            normalized[norm_key] = val
    return normalized


def derive_scope(explicit_scope: str | None, context: dict[str, Any]) -> str | None:
    """Derive canonical scope only from explicit scope or context present in input."""
    if explicit_scope is not None and not is_unknown_marker(explicit_scope):
        cleaned = explicit_scope.strip()
        if ":" in cleaned:
            prefix, rest = cleaned.split(":", 1)
            return f"{to_snake_case(prefix)}:{to_snake_case(rest)}"
        return to_snake_case(cleaned)

    for key in ("service", "team", "project", "environment"):
        val = context.get(key)
        if isinstance(val, str) and not is_unknown_marker(val):
            return f"{key}:{to_snake_case(val)}"
    return None


def scope_variants(scope: str | None) -> list[str]:
    """Return canonical scope variants (e.g. 'production' <-> 'environment:production')."""
    if scope is None or is_unknown_marker(scope):
        return []
    cleaned = scope.strip()
    if ":" in cleaned:
        prefix, rest = cleaned.split(":", 1)
        norm_prefix = to_snake_case(prefix)
        norm_rest = to_snake_case(rest)
        expanded = _TOKEN_EXPANSIONS.get(norm_rest, norm_rest)
        candidates = [cleaned, f"{norm_prefix}:{norm_rest}", f"{norm_prefix}:{expanded}"]
        if norm_prefix in {"environment", "env"}:
            candidates.extend([norm_rest, expanded])
    else:
        norm = to_snake_case(cleaned)
        expanded = _TOKEN_EXPANSIONS.get(norm, norm)
        candidates = [
            cleaned,
            norm,
            expanded,
            f"environment:{norm}",
            f"environment:{expanded}",
            f"env:{norm}",
            f"env:{expanded}",
        ]
    # Deduplicate preserving order
    return list(dict.fromkeys(c for c in candidates if c))


def scope_matches(stored_scope: str | None, filter_scope: str | None) -> bool:
    """Return True when ``stored_scope`` matches ``filter_scope`` across env prefix conventions."""
    if filter_scope is None or is_unknown_marker(filter_scope):
        return True
    if stored_scope is None:
        return False
    stored_variants = set(scope_variants(stored_scope))
    filter_set = set(scope_variants(filter_scope))
    return bool(stored_variants & filter_set)


def parse_temporal_expression(raw: str | datetime | date | None) -> datetime | None:
    """Parse an explicit ISO-8601 date/datetime into UTC; return None for missing/ambiguous text."""
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw.replace(tzinfo=UTC) if raw.tzinfo is None else raw.astimezone(UTC)
    if isinstance(raw, date):
        return datetime(raw.year, raw.month, raw.day, tzinfo=UTC)

    text = raw.strip()
    if is_unknown_marker(text):
        return None

    # Handle trailing 'Z' explicitly for strict ISO parsing
    iso_candidate = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        parsed_dt = datetime.fromisoformat(iso_candidate)
        return (
            parsed_dt.replace(tzinfo=UTC)
            if parsed_dt.tzinfo is None
            else parsed_dt.astimezone(UTC)
        )
    except ValueError:
        pass

    try:
        parsed_date = date.fromisoformat(text)
        return datetime(parsed_date.year, parsed_date.month, parsed_date.day, tzinfo=UTC)
    except ValueError:
        return None


def is_quote_grounded(quote: str | None, source_text: str) -> bool:
    """Check whether an extracted evidence quote appears in the source text."""
    if not quote or is_unknown_marker(quote):
        return False
    norm_quote = _WHITESPACE_RE.sub(" ", quote.strip()).lower()
    norm_source = _WHITESPACE_RE.sub(" ", source_text.strip()).lower()
    return bool(norm_quote) and norm_quote in norm_source
