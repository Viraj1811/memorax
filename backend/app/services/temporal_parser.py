"""Natural-language temporal query interpreter (UTC, dynamic relative to reference_time)."""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from app.db.base import utcnow

_MONTH_NAMES: dict[str, int] = {
    "january": 1,
    "jan": 1,
    "february": 2,
    "feb": 2,
    "march": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sep": 9,
    "sept": 9,
    "october": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "december": 12,
    "dec": 12,
}

_MONTH_ALT = "|".join(sorted(_MONTH_NAMES, key=len, reverse=True))

_ISO_DATETIME_RE = re.compile(
    r"\b(\d{4}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:[Zz]|[+-]\d{2}:\d{2})?)\b"
)
_ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_MONTH_DAY_YEAR_RE = re.compile(
    rf"\b({_MONTH_ALT})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s*(\d{{4}}))?\b",
    re.IGNORECASE,
)
_DAY_MONTH_YEAR_RE = re.compile(
    rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_ALT})(?:,?\s*(\d{{4}}))?\b",
    re.IGNORECASE,
)
_RELATIVE_DAYS_AGO_RE = re.compile(r"\b(\d+)\s+days?\s+ago\b", re.IGNORECASE)
_RELATIVE_WEEKS_AGO_RE = re.compile(r"\b(\d+)\s+weeks?\s+ago\b", re.IGNORECASE)
_RELATIVE_IN_DAYS_RE = re.compile(r"\bin\s+(\d+)\s+days?\b", re.IGNORECASE)
_YEAR_ONLY_RE = re.compile(r"\bin\s+(20\d{2}|19\d{2})\b", re.IGNORECASE)

_KNOWLEDGE_CUE_RE = re.compile(
    r"(?:what\s+(?:did\s+(?:we|the\s+system)\s+)?(?:know|knew)|"
    r"\b(?:known|knew|recorded|learned)\b)",
    re.IGNORECASE,
)
_VALID_CUE_RE = re.compile(
    r"(?:\b(?:true|valid|effective|active|happened|occurring)\b|"
    r"\bas\s+of\b)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class InterpretedTemporalQuery:
    """Structured UTC temporal coordinates derived from a natural-language query."""

    original_query: str
    valid_at: datetime | None = None
    known_at: datetime | None = None
    matched_expressions: list[str] = field(default_factory=list)
    interpretation_mode: str = "unmatched"


def _end_of_day_utc(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, 23, 59, 59, 999999, tzinfo=UTC)


def _start_of_day_utc(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=UTC)


def _extract_single_timestamp(
    fragment: str, *, reference_time: datetime
) -> tuple[datetime | None, str | None]:
    """Extract the first explicit or relative temporal expression from ``fragment``."""
    ref = (
        reference_time.astimezone(UTC)
        if reference_time.tzinfo
        else reference_time.replace(tzinfo=UTC)
    )
    is_before = bool(re.search(r"\b(?:before|prior\s+to)\b", fragment, re.IGNORECASE))

    if m := _ISO_DATETIME_RE.search(fragment):
        raw = m.group(1)
        iso = raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw
        try:
            dt = datetime.fromisoformat(iso)
            dt_utc = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
            return dt_utc, raw
        except ValueError:
            pass

    if m := _ISO_DATE_RE.search(fragment):
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            dt = (
                _start_of_day_utc(d) - timedelta(microseconds=1)
                if is_before
                else _end_of_day_utc(d)
            )
            return dt, m.group(0)
        except ValueError:
            pass

    if m := _MONTH_DAY_YEAR_RE.search(fragment):
        month = _MONTH_NAMES[m.group(1).lower()]
        day = int(m.group(2))
        year = int(m.group(3)) if m.group(3) else ref.year
        try:
            d = date(year, month, day)
            dt = (
                _start_of_day_utc(d) - timedelta(microseconds=1)
                if is_before
                else _end_of_day_utc(d)
            )
            return dt, m.group(0)
        except ValueError:
            pass

    if m := _DAY_MONTH_YEAR_RE.search(fragment):
        day = int(m.group(1))
        month = _MONTH_NAMES[m.group(2).lower()]
        year = int(m.group(3)) if m.group(3) else ref.year
        try:
            d = date(year, month, day)
            dt = (
                _start_of_day_utc(d) - timedelta(microseconds=1)
                if is_before
                else _end_of_day_utc(d)
            )
            return dt, m.group(0)
        except ValueError:
            pass

    if m := _RELATIVE_DAYS_AGO_RE.search(fragment):
        days = int(m.group(1))
        return ref - timedelta(days=days), m.group(0)

    if m := _RELATIVE_WEEKS_AGO_RE.search(fragment):
        weeks = int(m.group(1))
        return ref - timedelta(weeks=weeks), m.group(0)

    if m := _RELATIVE_IN_DAYS_RE.search(fragment):
        days = int(m.group(1))
        return ref + timedelta(days=days), m.group(0)

    lower = fragment.lower()
    if re.search(r"\byesterday\b", lower):
        return _end_of_day_utc((ref - timedelta(days=1)).date()), "yesterday"
    if re.search(r"\btomorrow\b", lower):
        return _end_of_day_utc((ref + timedelta(days=1)).date()), "tomorrow"
    if re.search(r"\blast\s+week\b", lower):
        return ref - timedelta(weeks=1), "last week"
    if re.search(r"\bnext\s+week\b", lower):
        return ref + timedelta(weeks=1), "next week"
    if re.search(r"\blast\s+month\b", lower):
        prev_month = ref.month - 1 or 12
        prev_year = ref.year if ref.month > 1 else ref.year - 1
        max_day = calendar.monthrange(prev_year, prev_month)[1]
        d = date(prev_year, prev_month, min(ref.day, max_day))
        return _end_of_day_utc(d), "last month"
    if re.search(r"\b(?:currently|now|today)\b", lower):
        return ref, "now"

    if m := _YEAR_ONLY_RE.search(fragment):
        year = int(m.group(1))
        return datetime(year, 12, 31, 23, 59, 59, 999999, tzinfo=UTC), m.group(0)

    return None, None


def _collect_all_expressions(
    text: str, *, reference_time: datetime
) -> list[tuple[int, datetime, str]]:
    """Find all non-overlapping temporal expressions ordered by position in ``text``."""
    results: list[tuple[int, datetime, str]] = []
    occupied: list[tuple[int, int]] = []

    def _overlaps(start: int, end: int) -> bool:
        return any(not (end <= s or start >= e) for s, e in occupied)

    patterns = [
        _ISO_DATETIME_RE,
        _ISO_DATE_RE,
        _MONTH_DAY_YEAR_RE,
        _DAY_MONTH_YEAR_RE,
        _RELATIVE_DAYS_AGO_RE,
        _RELATIVE_WEEKS_AGO_RE,
        _RELATIVE_IN_DAYS_RE,
        re.compile(
            r"\b(?:yesterday|tomorrow|last\s+week|next\s+week|last\s+month|currently|today|now)\b",
            re.IGNORECASE,
        ),
        _YEAR_ONLY_RE,
    ]
    for pattern in patterns:
        for match in pattern.finditer(text):
            if _overlaps(match.start(), match.end()):
                continue
            dt, label = _extract_single_timestamp(match.group(0), reference_time=reference_time)
            if dt is not None and label is not None:
                # Preserve surrounding "before/prior to <expr>" modifier if immediately preceding
                prefix = text[max(0, match.start() - 12) : match.start()]
                if re.search(r"\b(?:before|prior\s+to)\s+$", prefix, re.IGNORECASE):
                    dt_mod, _ = _extract_single_timestamp(
                        f"before {match.group(0)}", reference_time=reference_time
                    )
                    if dt_mod is not None:
                        dt = dt_mod
                occupied.append((match.start(), match.end()))
                results.append((match.start(), dt, label))

    results.sort(key=lambda item: item[0])
    return results


def interpret_temporal_query(
    query: str,
    *,
    reference_time: datetime | None = None,
) -> InterpretedTemporalQuery:
    """Interpret natural-language temporal phrases into UTC ``valid_at`` and ``known_at``.

    Examples:
        - "What was true on December 1, 2026?" -> valid_at=2026-12-01T23:59:59.999999Z
        - "What did the system know on 2026-12-01?" -> known_at=2026-12-01T23:59:59.999999Z
        - "What did we know on 2026-12-02 was true on 2026-12-01?" -> both valid_at & known_at
    """
    ref = reference_time or utcnow()
    ref_utc = ref.replace(tzinfo=UTC) if ref.tzinfo is None else ref.astimezone(UTC)

    found = _collect_all_expressions(query, reference_time=ref_utc)
    if not found:
        return InterpretedTemporalQuery(original_query=query, interpretation_mode="unmatched")

    valid_at: datetime | None = None
    known_at: datetime | None = None
    matched_labels: list[str] = []

    for pos, dt, label in found:
        matched_labels.append(label)
        # Inspect preceding context window (up to 48 chars or previous match) to classify
        window_start = max(0, pos - 48)
        preceding = query[window_start:pos]
        k_matches = list(_KNOWLEDGE_CUE_RE.finditer(preceding))
        v_matches = list(_VALID_CUE_RE.finditer(preceding))

        last_k = k_matches[-1].end() if k_matches else -1
        last_v = v_matches[-1].end() if v_matches else -1

        if last_k > last_v:
            known_at = dt
        else:
            valid_at = dt

    if valid_at is not None and known_at is not None:
        mode = "bitemporal"
    elif known_at is not None:
        mode = "transaction_time"
    else:
        mode = "valid_time"

    return InterpretedTemporalQuery(
        original_query=query,
        valid_at=valid_at,
        known_at=known_at,
        matched_expressions=matched_labels,
        interpretation_mode=mode,
    )
