"""Compare recorded output at comparable effort, without estimating thresholds."""

from __future__ import annotations

from datetime import date, timedelta
from statistics import median
from zoneinfo import ZoneInfo

from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.domain.sports import normalize_sport

from .metrics import metric_value, temperature


def _output(row: CanonicalRecord, sport: str) -> float | None:
    duration = metric_value(row.data, "duration_min")
    if not duration or row.quality_flags:
        return None
    if sport == "cycling":
        return metric_value(row.data, "avg_power_w") or None
    distance = metric_value(row.data, "distance_m")
    if sport in ("running", "swimming") and distance:
        return distance / (60 * duration)
    return None


def _match(
    older: CanonicalRecord, newer: CanonicalRecord, sport: str, ratings: dict[str, float],
) -> tuple[float, bool] | None:
    """Versioned comparison tolerances. Do not mix known protocol or environment changes."""
    a, b = older.data, newer.data
    if any(a.get(key) != b.get(key) for key in (
        "sport", "session_type", "workout_type", "route_id", "pool_length_m",
        "indoor", "open_water", "stroke", "swim_stroke", "comparison_key",
        "weather", "wind", "terrain", "equipment", "device_model", "power_meter_id",
        "surface", "weather_condition", "effort", "stroke_type",
    )):
        return None
    field = "duration_min" if sport == "cycling" else "distance_m"
    x, y = metric_value(a, field), metric_value(b, field)
    if not x or not y or abs(y - x) > 0.1 * max(x, y):
        return None
    h1, h2 = metric_value(a, "avg_hr"), metric_value(b, "avg_hr")
    r1, r2 = ratings.get(older.record_id), ratings.get(newer.record_id)
    if h1 and h2:
        if abs(h1 - h2) > 5 or not (20 <= h1 <= 250 and 20 <= h2 <= 250):
            return None
    elif r1 is None or r2 is None:
        return None
    if r1 is not None and r2 is not None and r1 != r2:
        return None
    t1, t2 = temperature(a, "avg_temperature_c"), temperature(b, "avg_temperature_c")
    if t1 is not None and t2 is not None and abs(t1 - t2) > 5:
        return None
    e1, e2 = metric_value(a, "elevation_gain_m"), metric_value(b, "elevation_gain_m")
    if e1 is not None and e2 is not None and abs(e1 - e2) > max(10, 0.15 * max(e1, e2)):
        return None
    if sport == "swimming":
        controlled = bool(
            metric_value(a, "pool_length_m") and not a.get("open_water")
            and a.get("sport") != "open_water_swimming"
        )
    else:
        controlled = a.get("indoor") is True or a.get("sport") in (
            "indoor_cycling", "virtual_ride", "treadmill_running",
        ) or (
            t1 is not None and t2 is not None
            and (sport == "cycling" or bool(a.get("route_id"))
                 or (e1 is not None and e2 is not None))
        )
    score = abs(y - x) / max(x, y) + (abs(h1 - h2) / 100 if h1 and h2 else 0.05)
    return score, controlled


def matched_performance(
    history: list[CanonicalRecord], sport: str, ratings: dict[str, float],
    end: date, zone: ZoneInfo,
) -> dict[str, object]:
    """One-to-one comparisons across consecutive local 21-day windows."""
    before: list[tuple[CanonicalRecord, float]] = []
    after: list[tuple[CanonicalRecord, float]] = []
    sources: set[str] = set()
    devices: set[str] = set()
    for row in history:
        age = (end - row.occurred_at.astimezone(zone).date()).days
        if not 0 <= age < 42 or normalize_sport(row.data.get("sport")) != sport:
            continue
        sources.add(row.evidence[0].source if row.evidence else "unattributed")
        if (device := row.data.get("device_id")) is not None:
            devices.add(str(device))
        if output := _output(row, sport):
            (before if age >= 21 else after).append((row, output))

    pairs: list[list[str]] = []
    deltas: list[float] = []
    older_days: set[date] = set()
    newer_days: set[date] = set()
    conditions_known = True
    before_count = len(before)
    for recent, output in reversed(after):
        candidates = [
            (not match[1], match[0], index)
            for index, (old, _) in enumerate(before)
            if (match := _match(old, recent, sport, ratings)) is not None
        ]
        if not candidates:
            continue
        uncertain, _, index = min(candidates)
        old, baseline = before.pop(index)
        older_days.add(old.occurred_at.astimezone(zone).date())
        newer_days.add(recent.occurred_at.astimezone(zone).date())
        pairs.append([old.record_id, recent.record_id])
        deltas.append((output / baseline - 1) * 100)
        conditions_known &= not uncertain

    enough = len(older_days) >= 2 and len(newer_days) >= 2
    comparable_source = len(sources) == 1 and "unattributed" not in sources and len(devices) <= 1
    direction, confidence = "insufficient", "insufficient"
    gaps = []
    if not enough:
        gaps.append("need two non-reused pairs on distinct days in each period")
    if not comparable_source:
        gaps.append("recording source changed or is unknown")
    if not conditions_known:
        gaps.append("environment or pool conditions are insufficiently documented")
    if enough:
        confidence = "moderate" if comparable_source and conditions_known else "low"
        if not comparable_source:
            direction = "verify_source"
        elif min(deltas) > 0:
            direction = "higher_output"
        elif max(deltas) < 0:
            direction = "lower_output"
        else:
            direction = "mixed_or_unchanged"
    return {
        "method": "matched_output/1",
        "metric": {"cycling": "avg_power_w", "running": "speed_mps",
                   "swimming": "speed_mps"}.get(sport),
        "before": {"start": str(end - timedelta(days=41)), "end": str(end - timedelta(days=21)),
                   "usable_sessions": before_count},
        "after": {"start": str(end - timedelta(days=20)), "end": str(end),
                  "usable_sessions": len(after)},
        "direction": direction,
        "confidence": confidence,
        "pair_count": len(pairs),
        "median_change_percent": round(median(deltas), 2) if confidence == "moderate" else None,
        "evidence_pairs": pairs[:10],
        "evidence_truncated": len(pairs) > 10,
        "data_gaps": gaps,
        "selection": (
            "Same sport and recorded protocol. Distance (cycling duration) within 10%, "
            "heart rate within 5 bpm or same explicit RPE, no conflicting RPE, "
            "device temperature within 5 C and ascent within 10 m or 15% when available."
        ),
        "interpretation": (
            "Observed output only. Verify course, session purpose, weather and equipment. "
            "No inferred thresholds, race prediction or progression clearance."
        ),
    }
