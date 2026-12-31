"""Device-neutral exposure and explicit session RPE on observed local days."""

from __future__ import annotations

from datetime import date
from typing import Any
from zoneinfo import ZoneInfo

from athlete_growth.domain.activity_matching import recordings
from athlete_growth.domain.records import CanonicalRecord

from .metrics import metric_value


def device_loads(record: CanonicalRecord) -> list[dict[str, object]]:
    """Only public source names and opaque record IDs, no vendor IDs or raw payloads."""
    return [
        {
            "record_id": member.record_id,
            "source": member.evidence[0].source if member.evidence else "unattributed",
            "training_load": metric_value(member.data, "training_load"),
            "quality_checked": not member.quality_flags,
        }
        for member in recordings(record)
    ]


def _windows(
    rows: list[CanonicalRecord], end: date, zone: ZoneInfo, field: str,
    ratings: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Four consecutive local weeks, with partial evidence separate from totals."""
    sessions = [0] * 4
    samples: list[list[float]] = [[], [], [], []]
    for row in rows:
        index = (end - row.occurred_at.astimezone(zone).date()).days // 7
        if not 0 <= index < 4:
            continue
        sessions[index] += 1
        value = metric_value(row.data, field)
        if not value or row.quality_flags:
            continue
        if ratings is not None:
            rating = ratings.get(row.record_id)
            if rating is None:
                continue
            value *= rating
        samples[index].append(value)
    totals = [
        sum(values) if values and len(values) == count else None
        for values, count in zip(samples, sessions, strict=True)
    ]
    prior = [v for v in totals[1:] if v is not None]
    baseline = sum(prior) / 3 if len(prior) == 3 else None
    recent = totals[0]
    return {
        "sessions_7d": sessions[0],
        "covered_7d": len(samples[0]),
        "known_7d": round(sum(samples[0]), 2) if samples[0] else None,
        "total_7d": round(recent, 2) if recent is not None else None,
        "previous_3_week_mean": round(baseline, 2) if baseline is not None else None,
        "change_percent": (
            round(100 * (recent / baseline - 1), 2)
            if baseline and recent is not None else None
        ),
        "weekly_totals_latest_first": [round(v, 2) if v is not None else None for v in totals],
        "weekly_sessions_latest_first": sessions,
        "weekly_covered_latest_first": [len(values) for values in samples],
        "coverage_scope": "observed sessions only; missing sync cannot be inferred",
    }


def independent_load(
    rows: list[CanonicalRecord], ratings: dict[str, float], end: date, zone: ZoneInfo,
) -> dict[str, Any]:
    return {
        "method": "session_rpe", "unit": "minutes_x_rpe_0_10",
        **_windows(rows, end, zone, "duration_min", ratings),
    }


def external_volume(
    rows: list[CanonicalRecord], end: date, zone: ZoneInfo,
) -> dict[str, Any]:
    return {
        "method": "observed_volume",
        "duration_min": _windows(rows, end, zone, "duration_min"),
        "distance_m": _windows(rows, end, zone, "distance_m"),
    }


def load_evidence(
    rows: list[CanonicalRecord], ratings: dict[str, float], zone: ZoneInfo,
) -> list[dict[str, object]]:
    result = []
    for row in rows:
        duration = metric_value(row.data, "duration_min")
        rating = ratings.get(row.record_id)
        result.append({
            "record_id": row.record_id,
            "date": row.occurred_at.astimezone(zone).date().isoformat(),
            "duration_min": duration,
            "rpe": rating,
            "session_rpe": (
                duration * rating if duration and rating is not None and not row.quality_flags
                else None
            ),
            "device_loads": device_loads(row),
        })
    return result
