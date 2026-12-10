"""Bounded same-type personal references with known mismatches excluded."""

from __future__ import annotations

from datetime import timedelta
from statistics import median
from typing import cast

from athlete_growth.domain.records import CanonicalRecord

from .aerobic_run import number


def aerobic_history(
    current: CanonicalRecord,
    records: list[CanonicalRecord],
) -> dict[str, object]:
    data = cast(dict[str, object], current.data)
    duration, distance = number(data, "duration_min"), number(data, "distance_m")
    rows: list[dict[str, object]] = []
    current_sources = {item.source for item in current.evidence}
    for record in sorted(records, key=lambda item: item.occurred_at, reverse=True):
        prior = cast(dict[str, object], record.data)
        if (
            record.athlete_id != current.athlete_id
            or record.quality_flags
            or not current.occurred_at - timedelta(days=180)
            <= record.occurred_at
            < current.occurred_at
            or prior.get("sport") != data.get("sport")
            or prior.get("session_type") != data.get("session_type")
            or {item.source for item in record.evidence} != current_sources
        ):
            continue
        minutes, meters = number(prior, "duration_min"), number(prior, "distance_m")
        if (
            not duration
            or not distance
            or not minutes
            or not meters
            or not 0.8 <= minutes / duration <= 1.2
            or not 0.8 <= meters / distance <= 1.2
        ):
            continue
        route = data.get("route_id")
        same_route = route is not None and route == prior.get("route_id")
        if route is not None and prior.get("route_id") is not None and not same_route:
            continue
        temp, prior_temp = number(data, "avg_temperature_c"), number(prior, "avg_temperature_c")
        if temp is not None and prior_temp is not None and abs(temp - prior_temp) > 3:
            continue
        rows.append(
            {
                "record_id": record.record_id,
                "occurred_at": record.occurred_at.isoformat(),
                "duration_min": minutes,
                "distance_m": meters,
                "pace_min_per_km": minutes / meters * 1000,
                "avg_hr": number(prior, "avg_hr"),
                "same_recorded_route": same_route,
                "temperature_comparison_available": temp is not None and prior_temp is not None,
            }
        )
        if len(rows) == 5:
            break
    return {
        "status": "descriptive_only" if len(rows) >= 3 else "insufficient_comparable_history",
        "sample_count": len(rows),
        "sessions": rows,
        "median_pace_min_per_km": round(
            median(cast(float, row["pace_min_per_km"]) for row in rows), 4
        )
        if len(rows) >= 3
        else None,
        "selection": "up to five recent, same source/type/sport; duration/distance within 20%; "
        "known route mismatches or device-temperature differences above 3C excluded",
        "limits": [
            "route equality does not control wind, humidity, effort or sensor changes",
            "unknown route or temperature remains uncontrolled; no fitness verdict",
            "sample count and 20%/3C tolerances are product heuristics",
        ],
    }
