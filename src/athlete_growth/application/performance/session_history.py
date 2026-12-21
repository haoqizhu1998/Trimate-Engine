"""Prior exposure and comparison cohorts from the same activity snapshot."""

from __future__ import annotations

from datetime import timedelta
from statistics import median

from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.domain.sports import normalize_sport

from .metrics import metric_value, performance_metrics


def similar_sessions(
    activities: list[CanonicalRecord],
    record: CanonicalRecord,
    sport: str,
    current_metrics: dict[str, float],
) -> dict[str, object]:
    """Describe prior sessions with similar exposure, without claiming fitness change."""
    metric = {
        "running": "pace_min_per_km",
        "cycling": "speed_km_per_hour",
        "swimming": "pace_min_per_100m",
    }.get(sport)
    duration = metric_value(record.data, "duration_min")
    distance = metric_value(record.data, "distance_m")
    empty: dict[str, object] = {
        "status": "insufficient",
        "sample_count": 0,
        "metric": metric,
        "current": current_metrics.get(metric) if metric else None,
        "median": None,
        "difference_percent": None,
        "evidence_ids": [],
        "limitations": ["effort, terrain and weather are not controlled"],
    }
    if metric is None or duration is None or distance is None or not current_metrics:
        return {**empty, "limitations": ["comparable sport, duration or distance unavailable"]}
    if record.quality_flags:
        return {**empty, "limitations": ["current activity has quality flags"]}
    source_names = {item.source for item in record.evidence}
    peers: list[tuple[CanonicalRecord, float]] = []
    for candidate in activities:
        if (
            candidate.record_id == record.record_id
            or candidate.quality_flags
            or {item.source for item in candidate.evidence} != source_names
            or not record.occurred_at - timedelta(days=180)
            <= candidate.occurred_at
            < record.occurred_at
            or normalize_sport(candidate.data.get("sport")) != sport
            or candidate.data.get("sport") != record.data.get("sport")
        ):
            continue
        candidate_duration = metric_value(candidate.data, "duration_min")
        candidate_distance = metric_value(candidate.data, "distance_m")
        if (
            candidate_duration is None
            or candidate_distance is None
            or not 0.8 <= candidate_duration / duration <= 1.2
            or not 0.8 <= candidate_distance / distance <= 1.2
        ):
            continue
        current_type = record.data.get("session_type")
        candidate_type = candidate.data.get("session_type")
        if current_type != candidate_type:
            continue
        value = performance_metrics(sport, candidate_duration, candidate_distance)
        if metric in value:
            peers.append((candidate, value[metric]))
    peers.sort(key=lambda item: item[0].occurred_at, reverse=True)
    peers = peers[:20]
    if len(peers) < 3:
        return {
            **empty,
            "sample_count": len(peers),
            "evidence_ids": [item.record_id for item, _ in peers],
            "limitations": ["fewer than three comparable prior sessions"],
        }
    return {
        "status": "descriptive",
        "sample_count": len(peers),
        "metric": metric,
        "current": current_metrics[metric],
        "median": round(median(value for _, value in peers), 3),
        "difference_percent": round(
            (current_metrics[metric] / median(value for _, value in peers) - 1) * 100,
            2,
        ),
        "direction": (
            "current_metric_higher"
            if current_metrics[metric] > median(value for _, value in peers)
            else "current_metric_lower"
            if current_metrics[metric] < median(value for _, value in peers)
            else "no_median_difference"
        ),
        "evidence_ids": [item.record_id for item, _ in peers],
        "selection": (
            "up to 20 most recent, same source and sport; prior 180 days; "
            "duration and distance within 20%"
        ),
        "limitations": [
            "effort, terrain and weather are not controlled",
            "difference is current metric minus reference median; for pace, lower is faster",
            "this is not a threshold, fitness trend or race prediction",
        ],
    }


def prior_duration_median(
    activities: list[CanonicalRecord], record: CanonicalRecord, sport: str
) -> float | None:
    durations = [
        duration
        for previous in activities
        if previous.record_id != record.record_id
        and previous.occurred_at < record.occurred_at
        and previous.occurred_at >= record.occurred_at - timedelta(days=180)
        and normalize_sport(previous.data.get("sport")) == sport
        if (duration := metric_value(previous.data, "duration_min")) is not None and duration > 0
    ]
    return round(median(durations), 2) if len(durations) >= 3 else None
