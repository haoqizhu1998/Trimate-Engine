"""Prepare in-memory activity evidence and explicitly project its public subset."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import cast

from athlete_growth.domain.records import CanonicalRecord, JsonValue
from athlete_growth.domain.sports import normalize_sport

from .endurance import device_loads
from .metrics import metric_value, safe_activity_metrics, temperature
from .segments import raw_lap_count, segment_metrics

_MAX_LAPS = 200
_WINDOW_FIELDS = {
    "offset_min",
    "sample_count",
    "distance_start_m",
    "distance_end_m",
    "distance_delta_m",
    "elapsed_seconds",
    "speed_mps_from_elapsed",
    "altitude_start_m",
    "altitude_end_m",
    "net_elevation_change_m",
    "net_grade_percent_estimate",
    "device_temperature_c_median",
    "recorded_grade_percent_median",
    "heart_rate_bpm_median",
    "power_w_median",
}


def _windows(context: dict[str, object]) -> list[dict[str, object]]:
    rows = context.get("windows")
    if not isinstance(rows, list):
        return []
    # Preserve indices even when an adapter supplied an unusable row.
    return [
        {
            key: value
            for key, value in row.items()
            if key in _WINDOW_FIELDS
            and isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
        }
        if isinstance(row, dict)
        else {}
        for row in rows
    ]


@dataclass(frozen=True, slots=True)
class ActivityEvidence:
    record: CanonicalRecord
    sport: str
    metrics: dict[str, JsonValue]
    segments: list[dict[str, object]]
    windows: list[dict[str, object]]
    metadata: dict[str, object]
    trace: dict[str, object]

    @classmethod
    def prepare(
        cls, record: CanonicalRecord, context: dict[str, object], *, full: bool = False
    ) -> ActivityEvidence:
        sport = normalize_sport(record.data.get("sport"))
        raw = record.data.get("laps")
        rows = raw if isinstance(raw, list) else []
        selected = rows if full and sport == "running" else rows[:_MAX_LAPS]
        segments = [segment_metrics(row, sport, i) for i, row in enumerate(selected, 1)]
        trace = {
            key: context[key]
            for key in (
                "analysis_intervals",
                "lap_intervals",
                "intervals_truncated",
                "trace_quality_flags",
            )
            if key in context
        }
        metadata: dict[str, object] = {
            key: value
            for key, value in context.items()
            if (key == "source" and isinstance(value, str))
            or (key == "windows_truncated" and isinstance(value, bool))
            or (
                key in ("window_minutes", "recorded_sample_count")
                and isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value)
            )
        }
        return cls(
            record,
            sport,
            safe_activity_metrics(record.data),
            segments,
            _windows(context),
            metadata,
            trace,
        )

    @property
    def laps(self) -> list[dict[str, JsonValue]]:
        raw = self.record.data.get("laps")
        if not isinstance(raw, list):
            return []
        return [
            cast(dict[str, JsonValue], row)
            for index, row in enumerate(self.segments[:_MAX_LAPS])
            if isinstance(raw[index], dict)
        ]

    def splits(self) -> list[dict[str, JsonValue]]:
        fields = (
            "avg_hr",
            "avg_power_w",
            "elevation_gain_m",
            "elevation_loss_m",
            "avg_temperature_c",
            "pace_min_per_km",
            "speed_km_per_hour",
            "pace_min_per_100m",
        )
        return [
            {
                "index": lap["index"],
                "duration_min": lap.get("duration_min"),
                "distance_m": lap.get("distance_m"),
                **{key: lap[key] for key in fields if key in lap},
            }
            for lap in self.laps
        ]

    def public_detail(self) -> dict[str, object]:
        record, sport, metrics, laps = self.record, self.sport, self.metrics, self.laps
        raw_laps = record.data.get("laps")
        total_recorded_laps = len(raw_laps) if isinstance(raw_laps, list) else 0
        source_reported_laps = raw_lap_count(record)
        environment = _environment_context(record, self.metadata, self.windows)
        gaps = _gaps(sport, record, laps)
        if source_reported_laps > total_recorded_laps:
            gaps.append("stored device laps are incomplete; re-sync or re-import the source")
        return {
            "record_id": record.record_id,
            "occurred_at": record.occurred_at.isoformat(),
            "sport": sport,
            "source_sport": metrics.get("sport"),
            "metrics": metrics,
            "laps": laps,
            "total_recorded_laps": total_recorded_laps,
            "source_reported_lap_count": source_reported_laps,
            "stored_laps_incomplete": source_reported_laps > total_recorded_laps,
            "environment_context": environment,
            "laps_truncated": (
                total_recorded_laps > _MAX_LAPS or source_reported_laps > total_recorded_laps
            ),
            "detail_sync": {
                "status": record.data.get("detail_status", "summary_only"),
                "missing_sections": record.data.get("detail_missing_sections", []),
                "recorded_sample_count": record.data.get("recorded_sample_count", 0),
                "original_file_cached": isinstance(record.data.get("original_fit_zip_sha256"), str),
            },
            "quality_flags": list(record.quality_flags),
            "source_count": len(record.evidence),
            "device_loads": device_loads(record),
            "data_gaps": gaps,
        }


def _environment_context(
    record: CanonicalRecord, context: dict[str, object], windows: list[dict[str, object]]
) -> dict[str, object]:
    """Project only bounded environmental summaries to the public result."""
    raw_laps = record.data.get("laps")
    lap_rows = (
        [
            {
                "index": index,
                **{
                    key: value
                    for key in ("elevation_gain_m", "elevation_loss_m", "avg_temperature_c")
                    if (
                        value := (
                            temperature(lap, key)
                            if key == "avg_temperature_c"
                            else metric_value(lap, key)
                        )
                    )
                    is not None
                },
            }
            for index, lap in enumerate(raw_laps[:_MAX_LAPS], start=1)
            if isinstance(lap, dict)
        ]
        if isinstance(raw_laps, list)
        else []
    )
    lap_rows = [row for row in lap_rows if len(row) > 1]
    result: dict[str, object] = {
        "status": "lap_summary_only" if lap_rows else "unavailable",
        "lap_environment": lap_rows,
        "time_windows": [],
        "time_window_count": 0,
        "time_windows_truncated": False,
        "limitations": [
            "device temperature is not independently verified ambient air temperature",
            "terrain and temperature are context, not proven causes of effort changes",
        ],
    }
    if not windows:
        return result
    useful = [
        (index, row)
        for index, row in enumerate(windows)
        if isinstance(row, dict)
        and any(
            key in row
            for key in (
                "net_grade_percent_estimate",
                "recorded_grade_percent_median",
                "device_temperature_c_median",
            )
        )
    ]
    if not useful:
        return result
    selected = {useful[0][0], useful[-1][0], useful[len(useful) // 2][0]}
    for key in (
        "net_grade_percent_estimate",
        "recorded_grade_percent_median",
        "device_temperature_c_median",
    ):
        available = [(index, cast(float, row[key])) for index, row in useful if key in row]
        if available:
            selected.add(min(available, key=lambda item: item[1])[0])
            selected.add(max(available, key=lambda item: item[1])[0])
    selected.update(index for index, _ in useful[:3])
    selected.update(index for index, _ in useful[-3:])
    result.update(
        {
            "status": "fit_time_windows",
            "source": context.get("source"),
            "window_minutes": context.get("window_minutes"),
            "recorded_sample_count": context.get("recorded_sample_count"),
            "time_windows": [windows[index] for index in sorted(selected)[:12]],
            "time_window_count": len(windows),
            "time_windows_truncated": context.get("windows_truncated", False),
        }
    )
    return result


def _gaps(sport: str, record: CanonicalRecord, laps: list[dict[str, JsonValue]]) -> list[str]:
    gaps = []
    if sport == "other":
        gaps.append("sport type unrecognized")
    if metric_value(record.data, "duration_min") is None:
        gaps.append("duration unavailable")
    if metric_value(record.data, "distance_m") is None:
        gaps.append("distance unavailable")
    if not laps:
        gaps.append("lap or interval details unavailable")
    if record.data.get("detail_status") == "partial":
        gaps.append("some Garmin activity detail sections unavailable")
    if sport == "cycling" and metric_value(record.data, "avg_power_w") is None:
        gaps.append("cycling power unavailable")
    if sport == "swimming" and record.data.get("pool_length_m") is None:
        gaps.append("pool length or open-water context unavailable")
    return gaps
