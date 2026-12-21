"""Compute execution once. Full reviews add history, specialist analysis and presentation."""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import cast

from athlete_growth.domain.records import CanonicalRecord, JsonValue

from .activity_evidence import ActivityEvidence
from .aerobic_history import aerobic_history
from .aerobic_run import analyze_aerobic_run
from .metrics import metric_value, performance_metrics
from .session_history import prior_duration_median, similar_sessions
from .session_report import analysis_sections, structured_report
from .session_type import analyze_type_and_execution


@dataclass(frozen=True, slots=True)
class SessionExecution:
    summary: dict[str, float]
    splits: list[dict[str, JsonValue]]
    card: dict[str, object]


def evaluate_execution(
    evidence: ActivityEvidence, activities: list[CanonicalRecord]
) -> SessionExecution:
    record, sport = evidence.record, evidence.sport
    duration = metric_value(evidence.metrics, "duration_min")
    distance = metric_value(evidence.metrics, "distance_m")
    splits = evidence.splits()
    card = analyze_type_and_execution(
        sport=sport,
        recorded_type=record.data.get("session_type"),
        duration_min=duration,
        laps=splits,
        windows=evidence.windows,
        prior_duration_median=prior_duration_median(activities, record, sport),
    )
    return SessionExecution(performance_metrics(sport, duration, distance), splits, card)


def analyze_session(
    record: CanonicalRecord,
    activities: list[CanonicalRecord],
    context: dict[str, object],
    *,
    aerobic_context: object = None,
) -> dict[str, object]:
    evidence = ActivityEvidence.prepare(record, context, full=True)
    detail = evidence.public_detail()
    sport, metrics = evidence.sport, evidence.metrics
    record_id = record.record_id
    result = evaluate_execution(evidence, activities)
    summary, lap_results, execution = result.summary, result.splits, result.card
    aerobic = analyze_aerobic_run(
        {**cast(dict[str, object], record.data), "lap_count": detail["source_reported_lap_count"]},
        evidence.segments,
        evidence.trace,
        execution,
        aerobic_context,
        quality_flags=record.quality_flags,
    )
    if aerobic is not None:
        aerobic["history_reference"] = aerobic_history(record, activities)
    uses_intervals = aerobic is not None and aerobic["data_basis"] == "timestamped_fit_intervals"
    if sport == "triathlon":
        raw_gaps = detail["data_gaps"]
        assert isinstance(raw_gaps, list)
        raw_gaps.append(
            "segment disciplines and transitions are required; no overall pace is calculated"
        )
    detail_sync = detail["detail_sync"]
    assert isinstance(detail_sync, dict)
    if detail_sync.get("recorded_sample_count", 0) and not uses_intervals:
        raw_gaps = detail["data_gaps"]
        assert isinstance(raw_gaps, list)
        environment = detail["environment_context"]
        assert isinstance(environment, dict)
        raw_gaps.append(
            "cached FIT samples were summarized in one-minute context windows; "
            "other point-level metrics are not analyzed"
            if environment["status"] == "fit_time_windows"
            else "recorded samples are cached but not yet analyzed point by point"
        )
    pacing = _lap_pacing_pattern(
        sport,
        lap_results,
        quality_flags=record.quality_flags,
        truncated=bool(detail["laps_truncated"]),
        session_type=record.data.get("session_type"),
    )
    similar = similar_sessions(activities, record, sport, summary)
    sections = analysis_sections(record, detail, summary, pacing, similar)
    report = structured_report(
        record,
        detail,
        summary,
        lap_results,
        pacing,
        similar,
        sections,
        execution,
        aerobic,
        uses_intervals=uses_intervals,
    )
    return {
        "record_id": record_id,
        "sport": sport,
        "summary": summary,
        "lap_splits": lap_results,
        "segment_paging": {
            "total_recorded_laps": detail["total_recorded_laps"],
            "source_reported_lap_count": detail["source_reported_lap_count"],
            "tool": "get_activity_segment_page",
            "all_recorded_laps_accessible": not detail["stored_laps_incomplete"],
        },
        "environment_context": detail["environment_context"],
        "lap_pacing_pattern": pacing,
        "similar_sessions": similar,
        "analysis_sections": sections,
        "type_specific_execution": execution,
        "structured_report": report,
        **({"aerobic_run_analysis": aerobic} if aerobic is not None else {}),
        "metrics": metrics,
        "quality_flags": detail["quality_flags"],
        "data_gaps": detail["data_gaps"],
        "evidence": {"record_id": record_id, "source_count": detail["source_count"]},
        "interpretation": "descriptive only; no threshold, race prediction or causal claim",
    }


def _lap_pacing_pattern(
    sport: str,
    laps: list[dict[str, JsonValue]],
    *,
    quality_flags: tuple[str, ...],
    truncated: bool,
    session_type: JsonValue | None,
) -> dict[str, object]:
    """Compare balanced split groups only when lap distances are near equal."""
    metric = {
        "running": "pace_min_per_km",
        "cycling": "speed_km_per_hour",
        "swimming": "pace_min_per_100m",
    }.get(sport)
    insufficient: dict[str, object] = {
        "status": "insufficient",
        "metric": metric,
        "lap_count": len(laps),
        "first_half_median": None,
        "second_half_median": None,
        "difference_percent": None,
    }
    if metric is None or quality_flags or truncated:
        return {**insufficient, "reason": "sport, quality or lap coverage is unsuitable"}
    if isinstance(session_type, str) and session_type in {"quality", "interval", "recovery"}:
        return {**insufficient, "reason": "structured or recovery laps are not comparable"}
    if len(laps) < 4 or len(laps) % 2:
        return {**insufficient, "reason": "at least four paired laps are required"}
    distances = [metric_value(lap, "distance_m") for lap in laps]
    durations = [metric_value(lap, "duration_min") for lap in laps]
    if any(value is None or value <= 0 for value in (*distances, *durations)):
        return {**insufficient, "reason": "lap distance or duration is missing"}
    valid_distances = [float(value) for value in distances if value is not None]
    typical = median(valid_distances)
    if any(not 0.8 <= value / typical <= 1.2 for value in valid_distances):
        return {**insufficient, "reason": "lap distances differ by more than 20%"}
    values = [
        performance_metrics(sport, duration, distance)[metric]
        for duration, distance in zip(durations, distances, strict=True)
    ]
    half = len(values) // 2
    first = median(values[:half])
    second = median(values[half:])
    paired_lap_observations: dict[str, dict[str, float]] = {}
    for field in ("avg_hr", "avg_power_w"):
        measurements = [metric_value(lap, field) for lap in laps]
        if all(value is not None and value > 0 for value in measurements):
            valid = [float(value) for value in measurements if value is not None]
            before = median(valid[:half])
            after = median(valid[half:])
            paired_lap_observations[field] = {
                "first_half_median": round(before, 2),
                "second_half_median": round(after, 2),
                "difference": round(after - before, 2),
            }
    return {
        "status": "descriptive",
        "metric": metric,
        "lap_count": len(values),
        "first_half_median": round(first, 3),
        "second_half_median": round(second, 3),
        "difference_percent": round((second / first - 1) * 100, 2),
        "paired_lap_observations": paired_lap_observations,
        "direction": (
            "second_half_metric_higher"
            if second > first
            else "second_half_metric_lower"
            if second < first
            else "no_median_difference"
        ),
        "selection": "equal count of first and second laps, each within 20% of median distance",
        "limitations": [
            "lap averages do not identify interval steps, pauses or terrain changes",
            "difference is second-half minus first-half; for pace, higher is slower",
            "heart-rate or power medians, when present, are observations, not causal proof",
            "within-session split pattern is not a fitness trend or diagnosis",
        ],
    }
