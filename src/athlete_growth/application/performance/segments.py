"""Normalize device laps and compare adjacent splits, including across page boundaries."""

from __future__ import annotations

from typing import cast

from athlete_growth.domain.records import CanonicalRecord, JsonValue
from athlete_growth.domain.sports import normalize_sport

from .intervals import aligned_lap_environment
from .metrics import metric_value, performance_metrics, temperature


def raw_lap_count(record: CanonicalRecord) -> int:
    count = record.data.get("lap_count")
    if type(count) is int and count >= 0:
        return count
    laps = record.data.get("laps")
    return len(laps) if isinstance(laps, list) else 0


def segment_metrics(raw: object, sport: str, index: int) -> dict[str, object]:
    row: dict[str, object] = {"index": index}
    if not isinstance(raw, dict):
        row["data_gaps"] = ["source lap is malformed"]
        return row
    source = cast(dict[str, JsonValue], raw)
    aliases = {
        "duration_min": ("duration_min", "durationSeconds", "lapTimeSeconds", "duration"),
        "distance_m": ("distance_m", "distanceMeters", "distanceM", "distance"),
        "avg_hr": ("avg_hr", "avgHr", "averageHeartRate"),
        "avg_power_w": ("avg_power_w", "avgPower", "averagePower"),
        "avg_cadence_rpm": ("avg_cadence_rpm", "avgCadence", "averageCadence"),
        "elevation_gain_m": ("elevation_gain_m", "elevationGain", "totalAscent"),
        "elevation_loss_m": ("elevation_loss_m", "elevationLoss", "totalDescent"),
    }
    for target, names in aliases.items():
        for name in names:
            value = metric_value(source, name)
            if value is not None:
                row[target] = value / 60 if target == "duration_min" and name != target else value
                break
    if "distance_m" not in row and (distance_km := metric_value(source, "distanceKm")) is not None:
        row["distance_m"] = distance_km * 1000
    for name in ("avg_temperature_c", "avgTemperature", "averageTemperature"):
        if (temp := temperature(source, name)) is not None:
            row["avg_temperature_c"] = temp
            break
    row.update(
        performance_metrics(
            sport,
            cast(float | None, row.get("duration_min")),
            cast(float | None, row.get("distance_m")),
        )
    )
    gaps = []
    if "duration_min" not in row or "distance_m" not in row:
        gaps.append("lap duration or distance is unavailable")
    if gaps:
        row["data_gaps"] = gaps
    return row


def _segment_comparison(
    sport: str,
    current: dict[str, object],
    previous: dict[str, object] | None,
    *,
    quality_flags: tuple[str, ...],
) -> dict[str, object]:
    if previous is None:
        return {"status": "first_segment"}
    if quality_flags:
        return {"status": "not_comparable", "reason": "activity quality flags"}
    distance = current.get("distance_m")
    prior_distance = previous.get("distance_m")
    if (
        not isinstance(distance, (int, float))
        or not isinstance(prior_distance, (int, float))
        or distance <= 0
        or prior_distance <= 0
        or abs(distance - prior_distance) / prior_distance > 0.2
    ):
        return {
            "status": "not_comparable",
            "reason": "adjacent lap distances differ or are missing",
        }
    metric = {
        "running": "pace_min_per_km",
        "swimming": "pace_min_per_100m",
        "cycling": (
            "avg_power_w"
            if "avg_power_w" in current and "avg_power_w" in previous
            else "speed_km_per_hour"
        ),
    }.get(sport)
    if metric is None:
        return {"status": "not_comparable", "reason": "mixed or unknown sport"}
    actual = current.get(metric)
    prior = previous.get(metric)
    if not isinstance(actual, (int, float)) or not isinstance(prior, (int, float)):
        return {"status": "not_comparable", "reason": "output metric is missing"}
    delta = round(float(actual) - float(prior), 3)
    result: dict[str, object] = {
        "status": "descriptive_adjacent_change",
        "metric": metric,
        "delta": delta,
        "direction": "higher" if delta > 0 else "lower" if delta < 0 else "unchanged",
        "meaning": "pace higher means slower; speed or power higher means faster/higher output",
    }
    heart_rate = current.get("avg_hr")
    prior_heart_rate = previous.get("avg_hr")
    if isinstance(heart_rate, (int, float)) and isinstance(prior_heart_rate, (int, float)):
        result["heart_rate_delta_bpm"] = round(float(heart_rate) - float(prior_heart_rate), 1)
    return result


def segment_page(
    record: CanonicalRecord, context: dict[str, object], *, offset: int, limit: int
) -> dict[str, object]:
    """Review every recorded device lap through bounded, stable pages."""
    sport = normalize_sport(record.data.get("sport"))
    raw = record.data.get("laps")
    source_laps = raw if isinstance(raw, list) else []
    total = len(source_laps)
    end = min(offset + limit, total)
    aligned = aligned_lap_environment(
        context,
        total_laps=total,
        indices=list(range(offset + 1, end + 1)),
    )
    segments: list[dict[str, object]] = []
    for position in range(offset, end):
        current = segment_metrics(source_laps[position], sport, position + 1)
        if position + 1 in aligned:
            current["aligned_environment"] = aligned[position + 1]
        previous = (
            segment_metrics(source_laps[position - 1], sport, position) if position > 0 else None
        )
        current["comparison_to_previous"] = _segment_comparison(
            sport, current, previous, quality_flags=record.quality_flags
        )
        segments.append(current)
    reported = raw_lap_count(record)
    gaps = []
    if not isinstance(raw, list):
        gaps.append("recorded device laps are unavailable")
    if reported != total:
        gaps.append("source lap count differs from stored lap rows")
    if record.quality_flags:
        gaps.append("activity has quality flags; adjacent comparisons are withheld")
    return {
        "record_id": record.record_id,
        "sport": sport,
        "source": "recorded_device_laps",
        "offset": offset,
        "limit": limit,
        "total_segments": total,
        "source_reported_lap_count": reported,
        "returned_segments": len(segments),
        "next_offset": end if end < total else None,
        "has_more": end < total,
        "segments": segments,
        "data_gaps": gaps,
        "interpretation": (
            "Each row is a recorded device lap. Adjacent differences describe "
            "output and heart-rate changes only; they do not establish training "
            "quality, fatigue, interval intent, or a cause."
        ),
    }
