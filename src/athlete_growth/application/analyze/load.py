"""Comparable training-load windows for Trimate."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from athlete_growth.domain.activity_matching import recordings
from athlete_growth.domain.records import CanonicalRecord


@dataclass(frozen=True, slots=True)
class LoadWindow:
    method: str | None
    acute: float | None
    chronic_weekly: float | None
    ratio: float | None
    comparable_count: int
    total_count: int
    gaps: tuple[str, ...]
    acute_count: int = 0


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if 0 <= value < math.inf else None


def declared_rpe(record: CanonicalRecord) -> float | None:
    """Accept only a declared numeric 0–10 rating, never a qualitative effort label."""
    if record.quality_flags or record.data.get("rpe_scale") not in (None, "0-10", "CR10", 10):
        return None
    rpe = _number(record.data.get("rpe"))
    return rpe if rpe is not None and rpe <= 10 else None


def recorded_rpe(record: CanonicalRecord) -> float | None:
    values = {
        rating for row in recordings(record) if (rating := declared_rpe(row)) is not None
    }
    return next(iter(values)) if len(values) == 1 else None


def _scores(record: CanonicalRecord, ratings: dict[str, float] | None) -> dict[str, float]:
    """A dual recording may support either device series, but counts once in each."""
    result = {}
    for row in recordings(record):
        load = _number(row.data.get("training_load"))
        if load is not None and not row.quality_flags:
            source = row.evidence[0].source if row.evidence else "unattributed"
            result[f"{source}:training_load"] = load
    if not result and not record.quality_flags:
        duration = _number(record.data.get("duration_min"))
        rpe = ratings.get(record.record_id) if ratings is not None else recorded_rpe(record)
        if duration and rpe is not None:
            result["session_rpe"] = duration * rpe
    return result


def comparable_load_window(
    activities: list[CanonicalRecord], *, as_of: datetime, acute_start: datetime,
    zone: ZoneInfo | None = None, ratings: dict[str, float] | None = None,
) -> LoadWindow:
    """Use the latest score family. Require all three previous weeks before a ratio."""
    current = [row for row in activities if row.occurred_at <= as_of]
    samples = [
        (row, scores) for row in current if (scores := _scores(row, ratings))
    ]
    if not samples:
        return LoadWindow(
            None, None, None, None, 0, len(current),
            ("comparable training-load scores unavailable",),
        )
    latest = max(samples, key=lambda item: (item[0].occurred_at, item[0].record_id))
    method = next(iter(latest[1]))
    comparable = [
        (row.occurred_at, scores[method]) for row, scores in samples if method in scores
    ]
    recent = [value for stamp, value in comparable if stamp >= acute_start]
    # Subtract calendar weeks in the profile zone before comparing absolute instants.
    local = acute_start.astimezone(zone) if zone else acute_start
    edges = [(local - timedelta(days=7 * i)).astimezone(UTC) for i in range(4)]
    prior = [
        [value for stamp, value in comparable if edges[i + 1] <= stamp < edges[i]]
        for i in range(3)
    ]
    complete = len(comparable) == len(current)
    attributed = not method.startswith("unattributed:")
    baseline_ready = complete and attributed and all(prior)
    chronic = sum(sum(week) for week in prior) / 3 if baseline_ready else None
    acute = sum(recent) if recent else None
    ratio = acute / chronic if chronic and acute is not None else None
    gaps = []
    if not complete:
        gaps.append("activity load scores use different or missing methods")
    if not baseline_ready:
        gaps.append("three prior weeks of attributed, same-method load are required for a ratio")
    if not attributed:
        gaps.append("device-load source is unattributed")
    if not recent:
        gaps.append("no current-week scores for the selected method")
    return LoadWindow(
        method,
        round(acute, 2) if acute is not None else None,
        round(chronic, 2) if chronic is not None else None,
        round(ratio, 3) if ratio is not None else None,
        len(comparable), len(current), tuple(gaps), len(recent),
    )
