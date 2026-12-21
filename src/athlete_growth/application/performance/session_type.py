"""Evidence-bounded workout structure recognition and type-specific execution facts."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from statistics import median
from typing import TypedDict


class _SampleGroup(TypedDict):
    phase: str
    rows: list[dict[str, float]]


def _value(row: Mapping[str, object], key: str) -> float | None:
    raw = row.get(key)
    if isinstance(raw, bool) or not isinstance(raw, (float, int)):
        return None
    value = float(raw)
    return value if math.isfinite(value) else None


def _observations(
    sport: str,
    laps: Sequence[Mapping[str, object]],
    windows: Sequence[Mapping[str, object]],
    duration_min: float | None,
) -> tuple[list[dict[str, float]], str, str]:
    """Prefer actual device laps; otherwise use complete one-minute FIT windows."""
    for source, rows in (("device_laps", laps), ("fit_minute_windows", windows)):
        if len(rows) < 4:
            continue
        if source == "device_laps" and duration_min is not None:
            summed = sum(_value(row, "duration_min") or 0 for row in rows)
            if summed < 0.8 * duration_min or summed > 1.2 * duration_min:
                continue
        use_power = sport == "cycling" and all(
            _value(row, "avg_power_w" if source == "device_laps" else "power_w_median")
            is not None for row in rows
        )
        metric = "power_w" if use_power else "speed_mps"
        observations: list[dict[str, float]] = []
        for index, row in enumerate(rows, start=1):
            duration = (
                _value(row, "duration_min")
                if source == "device_laps"
                else (_value(row, "elapsed_seconds") or 60) / 60
            )
            distance = _value(row, "distance_m")
            if use_power:
                output = _value(
                    row,
                    "avg_power_w" if source == "device_laps" else "power_w_median",
                )
            elif source == "device_laps":
                output = (
                    distance / (duration * 60)
                    if distance is not None and duration is not None and duration > 0
                    else None
                )
            else:
                output = _value(row, "speed_mps_from_elapsed")
            if output is None or output <= 0 or duration is None or duration <= 0:
                observations = []
                break
            gain = _value(row, "elevation_gain_m")
            loss = _value(row, "elevation_loss_m")
            grade = (
                ((gain or 0) - (loss or 0)) / distance * 100
                if source == "device_laps" and distance and distance > 0
                and (gain is not None or loss is not None)
                else _value(row, "recorded_grade_percent_median")
                if source == "fit_minute_windows" else None
            )
            if grade is None and source == "fit_minute_windows":
                grade = _value(row, "net_grade_percent_estimate")
            offset = _value(row, "offset_min")
            observations.append({
                "index": (
                    offset + 1 if source == "fit_minute_windows" and offset is not None
                    else float(index)
                ),
                "duration_min": duration,
                "output": output,
                **({"grade_percent": grade} if grade is not None else {}),
                **({"heart_rate_bpm": heart_rate} if (
                    heart_rate := _value(
                        row, "avg_hr" if source == "device_laps"
                        else "heart_rate_bpm_median"
                    )
                ) is not None else {}),
                **({"device_temperature_c": temperature} if (
                    temperature := _value(
                        row, "avg_temperature_c" if source == "device_laps"
                        else "device_temperature_c_median"
                    )
                ) is not None else {}),
            })
        if len(observations) >= 4:
            if source == "fit_minute_windows" and any(
                right["index"] - left["index"] != 1
                for left, right in zip(observations, observations[1:], strict=False)
            ):
                continue
            return observations, source, metric
    return [], "unavailable", "unavailable"


def _runs(samples: list[dict[str, float]]) -> list[_SampleGroup]:
    outputs = sorted(row["output"] for row in samples)
    low = outputs[(len(outputs) - 1) // 4]
    high = outputs[(3 * (len(outputs) - 1)) // 4]
    if low <= 0 or high / low < 1.2:
        return []
    midpoint = (low + high) / 2
    groups: list[_SampleGroup] = []
    for row in samples:
        label = "work" if row["output"] >= midpoint else "recovery"
        if groups and groups[-1]["phase"] == label:
            groups[-1]["rows"].append(row)
        else:
            groups.append({"phase": label, "rows": [row]})
    return groups


def _intervals(
    samples: list[dict[str, float]], metric: str
) -> dict[str, object] | None:
    groups = _runs(samples)
    work_positions = [index for index, group in enumerate(groups) if group["phase"] == "work"]
    if len(work_positions) < 2 or any(
        right - left != 2
        for left, right in zip(work_positions, work_positions[1:], strict=False)
    ):
        return None
    work_groups = [groups[index] for index in work_positions]
    recovery_groups = [groups[index + 1] for index in work_positions[:-1]]

    def average(group: _SampleGroup) -> float:
        rows = group["rows"]
        return sum(row["output"] * row["duration_min"] for row in rows) / sum(
            row["duration_min"] for row in rows
        )

    work_values = [average(group) for group in work_groups]
    recovery_values = [average(group) for group in recovery_groups]
    if not recovery_values or median(work_values) / median(recovery_values) < 1.2:
        return None
    if min(recovery_values) < 0.2 * median(work_values):
        return None  # A stopped timer or red light is not a training recovery bout.
    grade_work = [
        row["grade_percent"] for group in work_groups
        for row in group["rows"] if "grade_percent" in row
    ]
    grade_recovery = [
        row["grade_percent"] for group in recovery_groups
        for row in group["rows"] if "grade_percent" in row
    ]
    terrain_confounded = bool(
        metric == "speed_mps"
        and
        len(grade_work) >= 2 and len(grade_recovery) >= 1
        and abs(median(grade_work) - median(grade_recovery)) >= 2.5
    )
    first, last = work_values[0], work_values[-1]
    change = round((last / first - 1) * 100, 2)
    segments = []
    for group in groups:
        rows = group["rows"]
        segment = {
            "phase": group["phase"],
            "start_index": int(rows[0]["index"]),
            "end_index": int(rows[-1]["index"]),
            "duration_min": round(sum(row["duration_min"] for row in rows), 2),
            "mean_output": round(average(group), 3),
        }
        for key in ("heart_rate_bpm", "grade_percent", "device_temperature_c"):
            available = [row[key] for row in rows if key in row]
            if available:
                segment[f"median_{key}"] = round(median(available), 2)
        segments.append(segment)
    return {
        "work_bout_count": len(work_groups),
        "recovery_bout_count": len(recovery_groups),
        "work_duration_min": round(sum(
            segment["duration_min"] for segment in segments if segment["phase"] == "work"
        ), 2),
        "first_last_work_output_change_percent": change,
        "work_output_trend": (
            "lower_late" if change < -3 else "higher_late" if change > 3 else "similar"
        ),
        "terrain_confounded": terrain_confounded,
        "segments": segments[:24],
        "segments_truncated": len(segments) > 24,
    }


def analyze_type_and_execution(
    *,
    sport: str,
    recorded_type: object,
    duration_min: float | None,
    laps: Sequence[Mapping[str, object]],
    windows: Sequence[Mapping[str, object]],
    prior_duration_median: float | None,
) -> dict[str, object]:
    samples, source, metric = _observations(sport, laps, windows, duration_min)
    interval = (
        _intervals(samples, metric)
        if samples and sport in {"running", "cycling", "swimming"}
        else None
    )
    aliases = {
        "recovery": "recovery", "aerobic": "continuous", "long": "long",
        "interval": "interval", "quality": "quality_unspecified",
        "brick": "brick", "race": "race", "test": "test",
    }
    explicit = aliases.get(recorded_type) if isinstance(recorded_type, str) else None
    evidence: list[str] = []
    limitations: list[str] = []
    if explicit:
        training_type = explicit
        type_source = "recorded_session_type"
        evidence.append(f"recorded session type: {recorded_type}")
    elif sport == "triathlon":
        training_type = "multisport_unspecified"
        type_source = "sport_only"
        limitations.append("linked discipline and transition records are unavailable")
    elif interval and not interval["terrain_confounded"]:
        training_type = "interval"
        type_source = "automatically_inferred_structure"
        evidence.append(
            f"{interval['work_bout_count']} repeated work bouts separated by recovery"
        )
    elif (
        duration_min is not None and prior_duration_median is not None
        and prior_duration_median > 0 and duration_min >= 1.5 * prior_duration_median
    ):
        training_type = "long_relative_to_history"
        type_source = "automatically_inferred_duration"
        evidence.append("duration at least 1.5 times prior same-sport median")
    elif samples:
        training_type = "continuous_or_variable"
        type_source = "automatically_inferred_structure"
        evidence.append(f"{len(samples)} ordered {source} observations")
    else:
        training_type = "unclassified"
        type_source = "insufficient_structure"
        limitations.append("recorded steps, comparable laps or FIT windows unavailable")

    if interval and interval["terrain_confounded"]:
        limitations.append(
            "speed contrast coincides with terrain differences; work/recovery structure uncertain"
        )
    if explicit == "interval" and interval is None:
        limitations.append("interval work and recovery bouts could not be reconstructed")
    if interval and source == "fit_minute_windows":
        limitations.append("intervals shorter than one minute may be missed or blended")
    if interval and source == "device_laps":
        limitations.append("device laps are inferred bouts, not confirmed workout steps")
    if interval and metric == "speed_mps" and not any(
        "grade_percent" in sample for sample in samples
    ):
        limitations.append("terrain data unavailable to rule out hill-driven speed changes")
    if metric == "speed_mps" and sport == "cycling":
        limitations.append("cycling speed can vary with terrain, wind, drafting and stops")
    if metric == "speed_mps" and sport == "swimming":
        limitations.append("swim speed can vary with rests, turns and GPS accuracy")

    card: dict[str, object] = {
        "type": training_type,
        "source": type_source,
        "evidence_level": "partial" if limitations else "sufficient",
        "evidence": evidence,
        "limitations": limitations,
        "analysis_focus": {
            "interval": ["work_bout_repeatability", "recovery_bout_pattern", "terrain_context"],
            "long": ["duration_vs_history", "late_output", "internal_and_environment_context"],
            "long_relative_to_history": [
                "duration_vs_history", "late_output", "internal_and_environment_context"
            ],
            "continuous": ["output_stability", "internal_and_environment_context"],
            "continuous_or_variable": [
                "output_stability", "internal_and_environment_context"
            ],
            "recovery": ["observed_effort", "subjective_and_next_day_response"],
            "race": ["split_distribution", "confirmed_goal_comparison"],
            "test": ["protocol_validity", "repeatability"],
            "brick": ["linked_leg_execution", "transition_response"],
            "multisport_unspecified": ["linked_leg_execution", "transition_response"],
        }.get(training_type, ["observable_execution", "evidence_limits"]),
        "goal_attainment": "not_assessed_without_explicit_target",
        "output_metric": metric,
        "output_unit": "W" if metric == "power_w" else "m/s" if metric == "speed_mps" else None,
        "segment_source": source,
        "judgement": "insufficient_execution_detail",
    }
    if training_type == "interval" and interval and not interval["terrain_confounded"]:
        card.update(interval)
        card["judgement"] = interval["work_output_trend"]
    elif training_type in {
        "long", "long_relative_to_history", "continuous", "continuous_or_variable"
    }:
        card["duration_min"] = duration_min
        card["prior_same_sport_median_duration_min"] = prior_duration_median
        if samples and len(samples) >= 6:
            third = len(samples) // 3
            early = median(row["output"] for row in samples[:third])
            late = median(row["output"] for row in samples[-third:])
            change = round((late / early - 1) * 100, 2)
            card["early_late_output_change_percent"] = change
            card["judgement"] = (
                "late_output_lower" if change < -3
                else "late_output_higher" if change > 3 else "output_similar"
            )
            for key in ("heart_rate_bpm", "grade_percent", "device_temperature_c"):
                first_values = [row[key] for row in samples[:third] if key in row]
                last_values = [row[key] for row in samples[-third:] if key in row]
                if first_values and last_values:
                    card[f"early_late_{key}"] = {
                        "early_median": round(median(first_values), 2),
                        "late_median": round(median(last_values), 2),
                    }
    card["interpretation_limit"] = (
        "Observed execution only; no training effect, fatigue cause or planned target "
        "is inferred from these data. A 3% difference is a descriptive noise tolerance."
    )
    if card["judgement"] == "insufficient_execution_detail":
        card["evidence_level"] = "partial"
    return card
