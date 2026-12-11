"""Three equal-priority aerobic-run observations, with explicit evidence coverage."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import cast

from .aerobic_inputs import validate_aerobic_context

CORE = ("intensity_control", "process_stability", "late_endurance_maintenance")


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


def _delta(left: dict[str, object], right: dict[str, object], key: str) -> float | None:
    a, b = number(left, key), number(right, key)
    return round(b - a, 3) if a is not None and b is not None else None


def analyze_aerobic_run(
    data: dict[str, object],
    laps: list[dict[str, object]],
    trace: dict[str, object],
    execution: dict[str, object],
    context: object = None,
    *,
    quality_flags: tuple[str, ...] = (),
) -> dict[str, object] | None:
    supplied = validate_aerobic_context(context)
    sport = data.get("sport")
    if not isinstance(sport, str) or sport not in {
        "run",
        "running",
        "road_running",
        "treadmill_running",
    }:
        if supplied:
            raise ValueError("aerobic_context applies only to continuous road/treadmill running")
        return None
    if (
        isinstance(data.get("session_type"), str)
        and data.get("session_type")
        in {
            "interval",
            "quality",
            "race",
            "test",
            "brick",
            "recovery",
            "long",
        }
        or execution.get("type") in {"interval", "long_relative_to_history"}
    ):
        return None
    raw_spans = trace_spans(trace)
    from_trace = bool(raw_spans)
    spans = raw_spans or lap_spans(laps)
    recorded_duration = (number(data, "duration_min") or 0) * 60
    end = max([recorded_duration, *(row.end for row in spans)])
    start = 0.0
    explicit_main = "main_start_sec" in supplied
    if explicit_main:
        start, requested_end = (
            cast(float, supplied["main_start_sec"]),
            cast(float, supplied["main_end_sec"]),
        )
        if requested_end > end:
            raise ValueError("main-set boundaries exceed the recorded activity")
        if not from_trace:
            raise ValueError("elapsed main-set boundaries require timestamped FIT evidence")
        end = requested_end
    selected = clip(spans, start, end)
    observed = stats(selected)
    total_seconds = end - start
    paused = sum(
        row.duration
        for row in selected
        if not row.active and "timer_paused" in row.flags and "timer_transition" not in row.flags
    )
    expected = max(0.0, total_seconds - paused)
    covered = cast(float, observed["duration_sec"])
    coverage = min(100.0, covered / expected * 100) if expected else 0.0
    hr_seconds = cast(float, observed["hr_seconds"])
    hr_coverage = min(100.0, hr_seconds / expected * 100) if expected else 0.0
    source_reported = number(data, "lap_count") or len(laps)
    incomplete = source_reported > len(laps)
    truncated = trace.get("intervals_truncated") is True
    raw_trace_flags = trace.get("trace_quality_flags", [])
    trace_flags = (
        {flag for flag in raw_trace_flags if isinstance(flag, str)}
        if isinstance(raw_trace_flags, list)
        else {"invalid_trace_quality_metadata"}
    )
    broken = bool(
        quality_flags
        or truncated
        or trace_flags
        - {
            "lap_bounds_outside_record_coverage",
            "invalid_lap_bounds",
            "missing_lap_timestamp",
        }
        or incomplete
        or coverage < 99
        or any(set(row.flags) - {"missing_heart_rate"} for row in selected)
    )
    if not from_trace and len(spans) != len(laps):
        broken = True
    scope = {
        "source": "explicit_main_set" if explicit_main else "full_recorded_run_unsegmented",
        "start_sec": start,
        "end_sec": end,
        "phase_assignment": "user_supplied" if explicit_main else "no_warmup_or_cooldown_invented",
    }
    target = _target_comparison(selected, observed, supplied, from_trace, expected)
    pace_target = _pace_target_comparison(selected, supplied, from_trace, expected)
    conflicts = (
        ["pace_target_met_but_hr_exceeded"]
        if pace_target["status"] == "within_declared_pace_in_assessed_data"
        and target["status"] == "observed_target_exceedance"
        else []
    )
    dimensions = {key: {"priority": "core", "status": "unknown", "evidence": {}} for key in CORE}
    dimensions["intensity_control"].update(status=target["status"], evidence=target)
    dimensions["intensity_control"]["pace_target"] = pace_target
    dimensions["intensity_control"]["target_conflicts"] = conflicts
    if target["status"] == "unknown" and pace_target["status"] != "unknown":
        dimensions["intensity_control"]["status"] = "output_target_observed_intensity_unverified"
    cv = number(observed, "speed_cv_percent")
    dimensions["process_stability"].update(
        status="insufficient"
        if not spans or broken
        else "output_consistent"
        if (cv is not None and cv <= 5)
        else "variable_output",
        evidence={
            "speed_cv_percent": cv,
            "pace_min_per_km": observed["pace_min_per_km"],
            "scope": scope,
            "rule": "descriptive dispersion, not a physiological pass line",
        },
    )
    early = stats(clip(selected, start, start + total_seconds / 2))
    late = stats(clip(selected, start + total_seconds / 2, end))
    speed_a, speed_b = number(early, "speed_mps"), number(late, "speed_mps")
    speed_delta = round((speed_b / speed_a - 1) * 100, 3) if speed_a and speed_b else None
    hr_delta, temp_delta, grade_delta = (
        _delta(early, late, key) for key in ("avg_hr", "device_temperature_c", "grade_percent")
    )
    terrain_known = (
        from_trace
        and all(
            cast(float, row["grade_seconds"]) >= cast(float, row["duration_sec"]) * 0.99
            for row in (early, late)
        )
        and covered > 0
    )
    temperature_known = (
        all(
            cast(float, row["temperature_seconds"]) >= cast(float, row["duration_sec"]) * 0.99
            for row in (early, late)
        )
        and covered > 0
    )
    confounded = (
        grade_delta is not None
        and abs(grade_delta) > 0.5
        or temp_delta is not None
        and abs(temp_delta) > 2
    )
    grade_values = [row.grade for row in selected if row.valid_output and row.grade is not None]
    temp_values = [
        row.temperature for row in selected if row.valid_output and row.temperature is not None
    ]
    if (
        grade_values
        and max(grade_values) - min(grade_values) > 1
        or temp_values
        and max(temp_values) - min(temp_values) > 2
    ):
        confounded = True
    # Net lap grades can cancel hills; changing ascent/descent also blocks equivalence.
    densities = [
        ((number(row, "ascent_m") or 0) + (number(row, "descent_m") or 0))
        / max(cast(float, row["distance_m"]), 1)
        * 100
        for row in (early, late)
    ]
    if abs(densities[1] - densities[0]) > 0.5:
        confounded = True
    midpoint = start + total_seconds / 2
    independent_halves = (
        sum(row.valid_output and row.start >= start and row.end <= midpoint for row in selected)
        >= 2
        and sum(row.valid_output and row.start >= midpoint and row.end <= end for row in selected)
        >= 2
    )
    late_status = (
        "insufficient"
        if broken or not independent_halves or speed_delta is None
        else "context_confounded"
        if confounded
        else "observed_change_context_limited"
        if not (terrain_known and temperature_known)
        else "output_lower"
        if speed_delta < -3
        else "output_higher"
        if speed_delta > 3
        else "output_observed_internal_coverage_limited"
        if hr_coverage < 99
        else "output_maintained_with_higher_hr"
        if hr_delta is not None and hr_delta >= 5
        else "output_maintained"
        if hr_delta is not None
        else "output_maintained_internal_response_unknown"
    )
    evidence = {
        "early": early,
        "late": late,
        "output_change_percent": speed_delta,
        "heart_rate_change_bpm": hr_delta,
        "device_temperature_change_c": temp_delta,
        "grade_change_percentage_points": grade_delta,
        "terrain_coverage_complete": terrain_known,
        "temperature_coverage_complete": temperature_known,
        "comparison": "equal elapsed halves of declared scope; all coverage disclosed",
        "independent_halves": independent_halves,
    }
    dimensions["late_endurance_maintenance"].update(status=late_status, evidence=evidence)
    stable_output = cv is not None and cv <= 5 and speed_delta is not None and abs(speed_delta) <= 3
    decoupling_checks = {
        "explicit_main_required": explicit_main,
        "timestamped_trace_required": from_trace,
        "evidence_incomplete_or_invalid": not broken,
        "independent_half_observations_required": independent_halves,
        "selected_interval_too_short": total_seconds >= 1200,
        "environment_not_comparable": not confounded,
        "terrain_coverage_insufficient": terrain_known,
        "temperature_coverage_insufficient": temperature_known,
        "heart_rate_coverage_insufficient": hr_coverage >= 99.9,
        "output_not_stable": stable_output,
        "speed_or_heart_rate_missing": bool(
            speed_a and speed_b and number(early, "avg_hr") and number(late, "avg_hr")
        ),
    }
    unmet_conditions = [reason for reason, satisfied in decoupling_checks.items() if not satisfied]
    decoupling: dict[str, object] = {
        "status": "not_assessed",
        "difference_percent": None,
        "rule": "requires explicit main, complete trace HR, independent halves and comparable "
        "environment and output; no 5% decoupling pass line",
        "unmet_conditions": unmet_conditions,
        "eligibility": {
            "selected_elapsed_sec": total_seconds,
            "minimum_selected_elapsed_sec": 1200,
            "output_speed_cv_percent": cv,
            "maximum_output_speed_cv_percent": 5,
            "early_late_speed_change_percent": speed_delta,
            "maximum_absolute_speed_change_percent": 3,
            "heart_rate_coverage_percent": hr_coverage,
            "minimum_heart_rate_coverage_percent": 99.9,
            "interpretation": "engineering comparability gates; not physiological standards",
        },
    }
    if not unmet_conditions:
        first = cast(float, speed_a) / cast(float, early["avg_hr"])
        second = cast(float, speed_b) / cast(float, late["avg_hr"])
        decoupling.update(
            status="calculated",
            difference_percent=round((first - second) / first * 100, 3),
            method="descriptive_speed_hr_ratio_v1",
            scope=scope,
            interpretation="window-dependent proxy, not running economy, LT1 or a fitness verdict",
        )
    if not spans:
        distance, seconds = number(data, "distance_m"), number(data, "duration_min")
        speed = distance / (seconds * 60) if distance and seconds else None
        observed = {
            "basis": "activity_summary_only",
            "distance_m": distance,
            "duration_sec": seconds * 60 if seconds is not None else None,
            "avg_hr": number(data, "avg_hr"),
            "pace_min_per_km": 1000 / (speed * 60) if speed else None,
        }
    return {
        "profile": "aerobic_continuous_run",
        "profile_version": "1.1",
        "intensity_attribute": "not_physiologically_confirmed",
        "core_dimension_order": list(CORE),
        "core_dimensions": dimensions,
        "data_basis": "timestamped_fit_intervals"
        if from_trace
        else "device_lap_averages"
        if laps
        else "summary_only",
        "scope": scope,
        "observations": observed,
        "target_comparison": target,
        "pace_target_comparison": pace_target,
        "target_conflicts": conflicts,
        "decoupling": decoupling,
        "coverage": {
            "source_lap_count": len(laps),
            "source_reported_lap_count": source_reported,
            "output_coverage_percent": round(coverage, 2),
            "hr_coverage_percent": round(hr_coverage, 2),
            "known_paused_sec": paused,
            "unassessed_active_sec": max(0, expected - covered),
            "trace_quality_flags": trace.get("trace_quality_flags", []),
            "descriptive_coverage_gate_percent": 99,
            "trace_truncated": truncated,
            "source_laps_incomplete": incomplete,
        },
        "supplied_context": supplied,
        "next_actions": _actions(late_status, target["status"], supplied),
        "volume_comparison": {
            "target_duration_min": supplied.get("target_duration_min"),
            "actual_duration_min": data.get("duration_min"),
            "target_distance_m": supplied.get("target_distance_m"),
            "actual_distance_m": data.get("distance_m"),
            "rule": "explicit targets only; no plan completion is saved",
        },
        "limitations": [
            "device temperature is not ambient weather; wind, humidity and sunlight uncontrolled",
            "three independent observations; no inferred fatigue cause, adaptation "
            "or plan completion",
            "3% speed, 5 bpm HR, 0.5 grade points and 2C are disclosed descriptive tolerances",
            "caller targets are read-only statements, not persisted or validated LT1 tests",
            "lap averages cannot establish within-lap HR time in target or local hills",
            "decoupling needs at least 20 minutes of selected evidence; an engineering gate, "
            "not a physiological pass standard",
            "99% coverage is an engineering gate for descriptive trends; "
            "exact missing time is shown",
        ],
    }


def _target_comparison(
    spans: list[Span],
    observed: dict[str, object],
    context: dict[str, object],
    from_trace: bool,
    expected: float,
) -> dict[str, object]:
    low, high = number(context, "target_hr_min_bpm"), number(context, "target_hr_max_bpm")
    target_known = low is not None or high is not None
    valid = [row for row in spans if row.valid_output and row.hr is not None]
    assessed = inside = outside = 0.0
    if from_trace and target_known:
        for row in valid:
            if row.min_hr is None or row.max_hr is None:
                continue
            if (low is None or row.min_hr >= low) and (high is None or row.max_hr <= high):
                inside += row.duration
                assessed += row.duration
            elif high is not None and row.min_hr > high or low is not None and row.max_hr < low:
                outside += row.duration
                assessed += row.duration
    averages_outside = target_known and any(
        (high is not None and cast(float, row.hr) > high)
        or (low is not None and cast(float, row.hr) < low)
        for row in valid
    )
    return {
        "status": "unknown"
        if not target_known or not valid or (from_trace and not assessed)
        else "observed_target_exceedance"
        if averages_outside
        else "within_declared_target_in_assessed_data",
        "target": {"min_bpm": low, "max_bpm": high, "source": context.get("target_source")},
        "time_in_target_percent": round(inside / assessed * 100, 3) if assessed else None,
        "assessed_sec": assessed,
        "outside_sec": outside,
        "target_time_coverage_percent": round(assessed / expected * 100, 2) if expected else 0,
        "hr_coverage_percent": round(cast(float, observed["hr_seconds"]) / expected * 100, 2)
        if expected
        else 0,
        "basis": "sample_pair_endpoint_range_estimate"
        if from_trace
        else "lap_mean_observations_only",
    }


def _pace_target_comparison(
    spans: list[Span],
    context: dict[str, object],
    from_trace: bool,
    expected: float,
) -> dict[str, object]:
    low = number(context, "target_pace_min_per_km")
    high = number(context, "target_pace_max_per_km")
    known = low is not None or high is not None
    valid = [row for row in spans if row.valid_output]
    inside = outside = 0.0
    for row in valid if known else []:
        pace = row.duration / cast(float, row.distance) * 1000 / 60
        if (low is None or pace >= low) and (high is None or pace <= high):
            inside += row.duration
        else:
            outside += row.duration
    assessed = inside + outside
    return {
        "status": "unknown"
        if not known or not valid
        else "observed_pace_target_deviation"
        if outside
        else "within_declared_pace_in_assessed_data",
        "target": {
            "min_min_per_km": low,
            "max_min_per_km": high,
            "source": context.get("target_source"),
        },
        "assessed_sec": assessed if from_trace else None,
        "time_in_target_percent": round(inside / assessed * 100, 3)
        if from_trace and assessed
        else None,
        "coverage_percent": round(assessed / expected * 100, 2) if expected else 0,
        "basis": "sample_pair_mean_speed_estimate" if from_trace else "lap_mean_only",
        "interpretation": "pace compliance is separate from physiological intensity",
    }


def _actions(
    late: str,
    intensity: object,
    context: dict[str, object],
) -> list[dict[str, str]]:
    if (number(context, "pain") or 0) > 0:
        return [
            {
                "action": "review_reported_pain_before_training",
                "basis": "user reported pain; no readiness inference",
                "observe": "use injury-risk/recovery assessment before progression",
            }
        ]
    actions = []
    if intensity == "observed_target_exceedance":
        actions.append(
            {
                "action": "review sustained target exceedance before pursuing pace",
                "basis": "recorded HR exceeds the supplied target",
                "observe": "HR and user-reported conversational effort on the next comparable run",
            }
        )
    if late == "context_confounded":
        actions.append(
            {
                "action": "repeat on comparable terrain/environment before judging late endurance",
                "basis": "early/late environment differs",
                "observe": "late output and HR with environmental differences recorded",
            }
        )
    else:
        actions.append(
            {
                "action": "compare late output, HR and reported effort in the next same-type run",
                "basis": late,
                "observe": "RPE, pain and next-day response; never auto-add volume",
            }
        )
    return actions
