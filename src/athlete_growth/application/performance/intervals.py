"""Time-aligned environmental evidence shared by segment and session analysis."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import cast


def number(row: dict[str, object], key: str) -> float | None:
    value = row.get(key)
    return (
        float(value)
        if (
            not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)
        )
        else None
    )


@dataclass(frozen=True)
class Span:
    start: float
    end: float
    distance: float | None
    hr: float | None = None
    min_hr: float | None = None
    max_hr: float | None = None
    grade: float | None = None
    temperature: float | None = None
    gain: float | None = None
    loss: float | None = None
    active: bool = True
    flags: tuple[str, ...] = ()
    recorded_grade: float | None = None
    estimated_grade: float | None = None

    @property
    def duration(self) -> float:
        return self.end - self.start

    @property
    def valid_output(self) -> bool:
        return (
            self.active
            and not set(self.flags) - {"missing_heart_rate"}
            and self.distance is not None
            and self.distance > 0
            and self.duration > 0
        )


def trace_spans(trace: dict[str, object]) -> list[Span]:
    result: list[Span] = []
    raw = trace.get("analysis_intervals")
    if not isinstance(raw, list):
        return result
    previous_end = -math.inf
    for row in raw:
        if not isinstance(row, dict):
            continue
        start, end = number(row, "start_sec"), number(row, "end_sec")
        if start is None or end is None or start < 0 or end <= start:
            continue
        flags = [str(x) for x in row.get("quality_flags", [])]
        if start < previous_end:
            flags.append("overlapping_interval")
        previous_end = max(previous_end, end)
        hr = number(row, "avg_hr")
        if hr is not None and not 20 <= hr <= 250:
            hr = None
        grade = number(row, "recorded_grade_percent")
        if grade is None:
            grade = number(row, "net_grade_percent_estimate")
        result.append(
            Span(
                start,
                end,
                number(row, "distance_m"),
                hr,
                number(row, "min_hr"),
                number(row, "max_hr"),
                grade,
                number(row, "device_temperature_c"),
                number(row, "elevation_gain_m"),
                number(row, "elevation_loss_m"),
                row.get("timer_active") is True,
                tuple(flags),
                recorded_grade=number(row, "recorded_grade_percent"),
                estimated_grade=number(row, "net_grade_percent_estimate"),
            )
        )
    return result


def lap_spans(laps: list[dict[str, object]]) -> list[Span]:
    result: list[Span] = []
    cursor = 0.0
    for row in laps:
        duration = number(row, "duration_min")
        if duration is None or duration <= 0:
            continue
        distance = number(row, "distance_m")
        gain, loss = number(row, "elevation_gain_m"), number(row, "elevation_loss_m")
        grade = (
            ((gain or 0) - (loss or 0)) / distance * 100
            if (distance and (gain is not None or loss is not None))
            else None
        )
        result.append(
            Span(
                cursor,
                cursor + duration * 60,
                distance,
                number(row, "avg_hr"),
                grade=grade,
                temperature=number(row, "avg_temperature_c"),
                gain=gain,
                loss=loss,
            )
        )
        cursor += duration * 60
    return result


def clip(spans: list[Span], start: float, end: float) -> list[Span]:
    result = []
    for row in spans:
        left, right = max(start, row.start), min(end, row.end)
        if right > left:
            ratio = (right - left) / row.duration
            result.append(
                replace(
                    row,
                    start=left,
                    end=right,
                    distance=row.distance * ratio if row.distance is not None else None,
                    gain=row.gain * ratio if row.gain is not None else None,
                    loss=row.loss * ratio if row.loss is not None else None,
                )
            )
    return result


def weighted(spans: list[Span], field: str) -> tuple[float | None, float]:
    values = [
        (getattr(row, field), row.duration) for row in spans if getattr(row, field) is not None
    ]
    duration = sum(seconds for _, seconds in values)
    return (
        (sum(value * seconds for value, seconds in values) / duration, duration)
        if duration > 0
        else (None, 0)
    )


def stats(spans: list[Span]) -> dict[str, object]:
    valid = [row for row in spans if row.valid_output]
    duration = sum(row.duration for row in valid)
    distance = sum(row.distance or 0 for row in valid)
    speed = distance / duration if duration else None
    hr, hr_seconds = weighted(valid, "hr")
    grade, grade_seconds = weighted(valid, "grade")
    temp, temp_seconds = weighted(valid, "temperature")
    recorded_grade, recorded_grade_sec = weighted(valid, "recorded_grade")
    estimated_grade, estimated_grade_sec = weighted(valid, "estimated_grade")
    cv = (
        math.sqrt(
            sum(row.duration * ((row.distance or 0) / row.duration - speed) ** 2 for row in valid)
            / duration
        )
        / speed
        * 100
        if duration and speed
        else None
    )
    return {
        "duration_sec": round(duration, 2),
        "distance_m": round(distance, 2),
        "speed_mps": round(speed, 5) if speed else None,
        "pace_min_per_km": round(1000 / (speed * 60), 4) if speed else None,
        "avg_hr": round(hr, 3) if hr is not None else None,
        "hr_seconds": hr_seconds,
        "grade_percent": grade,
        "grade_seconds": grade_seconds,
        "recorded_grade_percent": recorded_grade,
        "estimated_net_grade_percent": estimated_grade,
        "recorded_grade_seconds": recorded_grade_sec,
        "estimated_grade_seconds": estimated_grade_sec,
        "device_temperature_c": temp,
        "temperature_seconds": temp_seconds,
        "speed_cv_percent": round(cv, 3) if cv is not None else None,
        "ascent_m": sum(row.gain or 0 for row in valid)
        if any(row.gain is not None for row in valid)
        else None,
        "descent_m": sum(row.loss or 0 for row in valid)
        if any(row.loss is not None for row in valid)
        else None,
    }


def aligned_lap_environment(
    trace: dict[str, object],
    *,
    total_laps: int,
    indices: list[int],
) -> dict[int, dict[str, object]]:
    bounds = trace.get("lap_intervals")
    if (
        not isinstance(bounds, list)
        or len(bounds) != total_laps
        or trace.get("intervals_truncated")
    ):
        return {}
    spans = trace_spans(trace)
    result = {}
    previous_end = -1.0
    for i, row in enumerate(bounds, 1):
        if not isinstance(row, dict) or row.get("index") != i:
            return {}
        start, end = number(row, "start_sec"), number(row, "end_sec")
        if start is None or end is None or start < previous_end or end <= start:
            return {}
        previous_end = end
        if i not in indices:
            continue
        current = clip(spans, start, end)
        summary = stats(current)
        result[i] = {
            "source": "timestamp_aligned_cached_fit",
            "start_sec": start,
            "end_sec": end,
            "coverage_percent": round(
                cast(float, summary["duration_sec"]) / (end - start) * 100, 2
            ),
            "avg_hr": summary["avg_hr"],
            "grade_percent": summary["grade_percent"],
            "recorded_grade_percent": summary["recorded_grade_percent"],
            "estimated_net_grade_percent": summary["estimated_net_grade_percent"],
            "grade_sources": [
                name
                for key, name in (
                    ("recorded_grade_seconds", "device_recorded"),
                    ("estimated_grade_seconds", "altitude_distance_estimate"),
                )
                if cast(float, summary[key]) > 0
            ],
            "device_temperature_c": summary["device_temperature_c"],
            "ascent_m": summary["ascent_m"],
            "descent_m": summary["descent_m"],
            "temperature_kind": "device_sensor_not_ambient_weather",
        }
    return result
