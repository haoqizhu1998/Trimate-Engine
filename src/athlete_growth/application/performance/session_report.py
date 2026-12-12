"""Map computed evidence to the six-section session report contract."""

from __future__ import annotations

from typing import cast

from athlete_growth.domain.records import CanonicalRecord, JsonValue

from .metrics import metric_value

_REPORT_VARIANTS = {
    "trail_running": "running",
    "road_running": "running",
    "treadmill_running": "running",
    "road_biking": "outdoor_cycling",
    "road_cycling": "outdoor_cycling",
    "mountain_biking": "outdoor_cycling",
    "indoor_cycling": "indoor_cycling",
    "virtual_ride": "indoor_cycling",
    "lap_swimming": "pool_swimming",
    "open_water_swimming": "open_water_swimming",
    "triathlon": "triathlon",
    "multisport": "triathlon",
    "brick": "brick",
    "brick_workout": "brick",
    "bike_run_brick": "brick",
}

_UNANALYZED_BY_VARIANT = {
    "running": ("GAP", "EF", "Pa:Hr", "rTSS", "running_dynamics"),
    "cycling": ("NP", "IF", "VI", "TSS", "Pw:Hr"),
    "outdoor_cycling": ("NP", "IF", "VI", "TSS", "Pw:Hr"),
    "indoor_cycling": ("NP", "IF", "TSS", "Pw:Hr", "ERG_execution"),
    "swimming": ("SWOLF", "stroke_metrics", "CSS_comparison", "sTSS"),
    "pool_swimming": ("SWOLF", "stroke_metrics", "CSS_comparison", "sTSS"),
    "open_water_swimming": ("navigation_loss", "stroke_metrics", "sTSS"),
    "triathlon": ("leg_splits", "T1_T2", "cross_sport_load"),
    "brick": ("linked_bike_run_legs", "T2", "transition_response"),
}

_REPORT_SECTION_ORDER = (
    "training_summary",
    "body_state",
    "current_training_goal",
    "detailed_data_analysis",
    "cause_analysis",
    "future_recommendations",
)


def structured_report(
    record: CanonicalRecord,
    detail: dict[str, object],
    summary: dict[str, float],
    laps: list[dict[str, JsonValue]],
    pacing: dict[str, object],
    similar: dict[str, object],
    analysis: dict[str, object],
    execution: dict[str, object],
    aerobic: dict[str, object] | None,
    *,
    uses_intervals: bool,
) -> dict[str, object]:
    """Provide a sport-aware report contract without manufacturing a coach conclusion."""
    sport = str(detail["sport"])
    raw_sport = record.data.get("sport")
    source_sport = raw_sport.strip().lower().replace(" ", "_") if isinstance(raw_sport, str) else ""
    variant = _REPORT_VARIANTS.get(source_sport, sport)
    metrics = detail["metrics"]
    assert isinstance(metrics, dict)
    sport_keys = {
        "running": ("elevation_gain_m", "avg_cadence_rpm"),
        "cycling": ("avg_power_w", "avg_cadence_rpm", "elevation_gain_m"),
        "outdoor_cycling": ("avg_power_w", "avg_cadence_rpm", "elevation_gain_m"),
        "indoor_cycling": ("avg_power_w", "avg_cadence_rpm"),
        "swimming": (),
        "pool_swimming": (),
        "open_water_swimming": (),
        "triathlon": (),
        "brick": (),
    }.get(variant, ())
    sport_metrics = {key: metrics[key] for key in sport_keys if key in metrics}
    sport_metrics.update(summary)
    if variant == "pool_swimming":
        pool_length = metric_value(record.data, "pool_length_m")
        if pool_length is not None and pool_length > 0:
            sport_metrics["pool_length_m"] = pool_length
    external = analysis["external_output"]
    internal = analysis["internal_response"]
    intent = analysis["training_intent"]
    quality = analysis["evidence_quality"]
    assert isinstance(external, dict) and isinstance(internal, dict)
    assert isinstance(intent, dict) and isinstance(quality, dict)
    external_metrics = external["metrics"]
    assert isinstance(external_metrics, dict)
    observed = {key: value for key, value in external_metrics.items() if key not in summary}
    report: dict[str, object] = {
        "schema_version": "3.0",
        "section_order": list(_REPORT_SECTION_ORDER),
        "sport_module": {
            "variant": variant,
            "observed_metrics": {
                key: value for key, value in sport_metrics.items() if key not in summary
            },
            "calculated_metrics": summary,
            "not_yet_analyzed_by_product": list(_UNANALYZED_BY_VARIANT.get(variant, ())),
        },
        "sections": {
            "training_summary": {
                "session": analysis["session"],
                "actual_duration_min": metrics.get("duration_min"),
                "actual_distance_m": metrics.get("distance_m"),
                "primary_metric": summary,
                "execution_judgement": execution["judgement"],
                "identified_type": execution["type"],
                "status": (
                    "execution_interpreted"
                    if execution["judgement"] != "insufficient_execution_detail"
                    else "limited_evidence"
                ),
            },
            "body_state": {
                "observed_internal": internal["metrics"],
                "subjective_response": "not_confirmed",
                "recent_wellness": "read_today_report_and_check_ins_separately",
            },
            "current_training_goal": {
                "recorded_session_type": intent["recorded_session_type"],
                "saved_goal": "read_list_goals_separately",
                "training_purpose": "not_confirmed",
                "automatically_identified_type": execution["type"],
                "type_source": execution["source"],
                "plan_completion": "not_assessed",
            },
            "detailed_data_analysis": {
                "type_specific_execution_card": execution,
                "observed_external": observed,
                "calculated_output": summary,
                "speed_cross_check": external["speed_cross_check"],
                "segments": {
                    "status": "recorded_laps" if laps else "unavailable",
                    "row_source": "lap_splits",
                    "row_count": len(laps),
                    "total_recorded_rows": detail["total_recorded_laps"],
                    "all_rows_tool": "get_activity_segment_page",
                    "rows_truncated": bool(detail["laps_truncated"]),
                    "fixed_distance_splits_computed": False,
                    "comparable_half_pattern": pacing,
                },
                "personal_history": similar,
                "environment_context": detail["environment_context"],
            },
            "cause_analysis": {
                "status": "requires_contextual_interpretation",
                "observed_execution_pattern": execution["judgement"],
                "environment_context": detail["environment_context"],
                "rule": (
                    "separate observed associations, plausible factors and unknowns; "
                    "do not claim a cause from averages or lap halves alone"
                ),
            },
            "future_recommendations": {
                "status": "requires_goal_and_athlete_context",
                "rule": (
                    "recommend specific next-session or next-week actions tied to evidence; "
                    "plan changes require preview"
                ),
            },
        },
        "evidence_and_gaps": {
            **quality,
            "unconfirmed_context": ["training_purpose", "RPE", "pain", "environment", "fueling"],
            "sample_series_analyzed": (
                uses_intervals or execution["segment_source"] == "fit_minute_windows"
            ),
            "sample_environment_windows_analyzed": (
                isinstance(environment_context := detail.get("environment_context"), dict)
                and environment_context.get("status") == "fit_time_windows"
            ),
        },
    }
    if aerobic is not None:
        report_sections = cast(dict[str, dict[str, object]], report["sections"])
        report_sections["training_summary"]["core_dimensions"] = aerobic["core_dimensions"]
        report_sections["training_summary"]["core_dimension_order"] = aerobic[
            "core_dimension_order"
        ]
        report_sections["detailed_data_analysis"]["aerobic_run_analysis"] = aerobic
        report_sections["cause_analysis"]["aerobic_environment_constraints"] = aerobic[
            "limitations"
        ]
        report_sections["future_recommendations"]["evidence_bound_actions"] = aerobic[
            "next_actions"
        ]
    return report


def analysis_sections(
    record: CanonicalRecord,
    detail: dict[str, object],
    summary: dict[str, float],
    pacing: dict[str, object],
    similar: dict[str, object],
) -> dict[str, object]:
    metrics = detail["metrics"]
    assert isinstance(metrics, dict)
    sync = detail["detail_sync"]
    assert isinstance(sync, dict)
    gaps = detail["data_gaps"]
    assert isinstance(gaps, list)
    external_keys = (
        "duration_min",
        "distance_m",
        "avg_speed_mps",
        "avg_power_w",
        "avg_cadence_rpm",
        "elevation_gain_m",
        "avg_temperature_c",
    )
    internal_keys = ("avg_hr", "max_hr", "training_load")
    external = {key: metrics[key] for key in external_keys if key in metrics}
    internal = {key: metrics[key] for key in internal_keys if key in metrics}
    speed_check: dict[str, object] | None = None
    duration = metric_value(metrics, "duration_min")
    distance = metric_value(metrics, "distance_m")
    device_speed = metric_value(metrics, "avg_speed_mps")
    if summary and duration and distance and device_speed:
        calculated_speed = distance / (duration * 60)
        difference = (calculated_speed / device_speed - 1) * 100
        speed_check = {
            "calculated_mps": round(calculated_speed, 3),
            "recorded_avg_mps": round(device_speed, 3),
            "difference_percent": round(difference, 2),
            "status": "different" if abs(difference) > 2 else "close",
            "interpretation": (
                "The two speed values may use different moving or elapsed time bases; "
                "do not explain the difference as a fitness change."
            ),
        }
    session_type = record.data.get("session_type")
    return {
        "session": {
            "status": "observed",
            "occurred_at": record.occurred_at.isoformat(),
            "sport": detail["sport"],
            "name": metrics.get("name"),
            "record_id": record.record_id,
        },
        "external_output": {
            "status": "observed" if external else "insufficient",
            "metrics": {**external, **summary},
            "speed_cross_check": speed_check,
            "calculation_basis": (
                "pace or speed is calculated from stored duration_min and distance_m; "
                "moving versus elapsed duration may differ by source"
            )
            if summary
            else None,
        },
        "internal_response": {
            "status": "observed_without_personal_reference" if internal else "insufficient",
            "metrics": internal,
            "limitation": (
                "averages and device load alone cannot establish intensity zones, "
                "fatigue, recovery or training effect; athlete RPE and symptoms are separate"
            ),
        },
        "within_session_pattern": {
            "status": pacing["status"],
            "metric": pacing["metric"],
            "direction": pacing.get("direction"),
            "difference_percent": pacing["difference_percent"],
            "paired_lap_observations": pacing.get("paired_lap_observations", {}),
            "lap_count": pacing["lap_count"],
            "limitation": (
                "lap halves are descriptive; they do not prove fatigue, pacing error "
                "or fitness change"
            ),
        },
        "history_reference": {
            "status": similar["status"],
            "sample_count": similar["sample_count"],
            "metric": similar["metric"],
            "direction": similar.get("direction"),
            "difference_percent": similar["difference_percent"],
            "limitation": (
                "prior sessions are only similar in recorded sport, duration and "
                "distance; effort, terrain, weather and intent are uncontrolled"
            ),
        },
        "training_intent": {
            "status": "recorded"
            if isinstance(session_type, str) and session_type
            else "not_recorded",
            "recorded_session_type": session_type if isinstance(session_type, str) else None,
            "plan_execution": "not_assessed; compare with a user-confirmed plan session",
        },
        "evidence_quality": {
            "status": "flagged" if record.quality_flags else "unflagged",
            "quality_flags": list(record.quality_flags),
            "sources": sorted({item.source for item in record.evidence}),
            "detail_status": sync.get("status"),
            "recorded_sample_count": sync.get("recorded_sample_count", 0),
            "data_gaps": gaps,
        },
    }
