"""Shared numeric validation and sport-specific output units."""

from __future__ import annotations

import math

from athlete_growth.domain.records import JsonValue

_SAFE_METRICS = (
    "name",
    "sport",
    "duration_min",
    "distance_m",
    "avg_hr",
    "max_hr",
    "avg_speed_mps",
    "avg_power_w",
    "avg_cadence_rpm",
    "elevation_gain_m",
    "avg_temperature_c",
    "training_load",
)


def metric_value(data: dict[str, JsonValue], key: str) -> float | None:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) and value >= 0 else None


def temperature(data: dict[str, JsonValue], key: str) -> float | None:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        return None
    number = float(value)
    return number if math.isfinite(number) and -40 <= number <= 70 else None


def performance_metrics(
    sport: str, duration: float | None, distance: float | None
) -> dict[str, float]:
    if duration is None or distance is None or duration <= 0 or distance <= 0:
        return {}
    if sport == "running":
        return {"pace_min_per_km": round(duration / (distance / 1000), 3)}
    if sport == "cycling":
        return {"speed_km_per_hour": round((distance / 1000) / (duration / 60), 3)}
    if sport == "swimming":
        return {"pace_min_per_100m": round(duration / (distance / 100), 3)}
    return {}


def safe_activity_metrics(data: dict[str, JsonValue]) -> dict[str, JsonValue]:
    metrics: dict[str, JsonValue] = {}
    for key in _SAFE_METRICS:
        if key in {"name", "sport"}:
            value = data.get(key)
            if isinstance(value, str):
                metrics[key] = value[:200]
        else:
            number = (
                temperature(data, key) if key == "avg_temperature_c" else metric_value(data, key)
            )
            if number is not None:
                metrics[key] = number
    return metrics
