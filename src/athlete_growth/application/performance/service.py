"""Sport-aware descriptive analysis; never infer unobserved thresholds or race results."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, time, timedelta
from statistics import median
from typing import cast
from zoneinfo import ZoneInfo

from athlete_growth.application.analyze.load import comparable_load_window
from athlete_growth.application.performance.aerobic_history import aerobic_history
from athlete_growth.application.performance.aerobic_run import (
    aligned_lap_environment,
    analyze_aerobic_run,
)
from athlete_growth.application.performance.session_type import analyze_type_and_execution
from athlete_growth.domain.records import CanonicalRecord, JsonValue
from athlete_growth.ports.activity_context import ActivityContextReader
from athlete_growth.ports.repositories import CanonicalRecordRepository

SPORTS = ("running", "cycling", "swimming", "triathlon")
_ALIASES = {
    "run": "running",
    "running": "running",
    "trail_running": "running",
    "treadmill_running": "running",
    "road_running": "running",
    "cycling": "cycling",
    "biking": "cycling",
    "road_biking": "cycling",
    "road_cycling": "cycling",
    "indoor_cycling": "cycling",
    "virtual_ride": "cycling",
    "mountain_biking": "cycling",
    "swim": "swimming",
    "swimming": "swimming",
    "lap_swimming": "swimming",
    "open_water_swimming": "swimming",
    "triathlon": "triathlon",
    "multisport": "triathlon",
    "brick": "triathlon",
    "brick_workout": "triathlon",
    "bike_run_brick": "triathlon",
}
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
_MAX_LAPS = 200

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


def normalize_sport(raw: object) -> str:
    if not isinstance(raw, str):
        return "other"
    return _ALIASES.get(raw.strip().lower().replace(" ", "_"), "other")


def _number(data: dict[str, JsonValue], key: str) -> float | None:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) and value >= 0 else None


def _temperature(data: dict[str, JsonValue], key: str) -> float | None:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        return None
    number = float(value)
    return number if math.isfinite(number) and -40 <= number <= 70 else None


def _performance_metrics(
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


def _safe_activity_metrics(data: dict[str, JsonValue]) -> dict[str, JsonValue]:
    metrics: dict[str, JsonValue] = {}
    for key in _SAFE_METRICS:
        if key in {"name", "sport"}:
            value = data.get(key)
            if isinstance(value, str):
                metrics[key] = value[:200]
        else:
            number = _temperature(data, key) if key == "avg_temperature_c" else _number(data, key)
            if number is not None:
                metrics[key] = number
    return metrics


class EndurancePerformanceService:
    """Read only current, athlete-owned canonical records and report evidence gaps."""

    def __init__(
        self,
        athlete_id: str,
        records: CanonicalRecordRepository,
        *,
        timezone_name: str = "UTC",
        now: datetime | None = None,
        context_reader: ActivityContextReader | None = None,
    ) -> None:
        self.athlete_id = athlete_id
        self.records = records
        self.timezone = ZoneInfo(timezone_name)
        self.now = now or datetime.now(UTC)
        self.context_reader = context_reader

    def _current(self, kind: str, record_id: str) -> CanonicalRecord:
        selected = next(
            (
                record
                for record in self.records.list_current(self.athlete_id, kind=kind)
                if record.record_id == record_id
            ),
            None,
        )
        if selected is None:
            raise ValueError(f"current {kind} record not found")
        return selected

    def get_activity_detail(
        self, record_id: str, *, _include_analysis_windows: bool = False
    ) -> dict[str, object]:
        record = self._current("activity", record_id)
        sport = normalize_sport(record.data.get("sport"))
        metrics = _safe_activity_metrics(record.data)
        laps = self._laps(record)
        raw_laps = record.data.get("laps")
        total_recorded_laps = len(raw_laps) if isinstance(raw_laps, list) else 0
        source_reported_laps = self._raw_lap_count(record)
        environment = self._environment_context(
            record, include_analysis_windows=_include_analysis_windows
        )
        analysis_windows = environment.pop("_analysis_windows", [])
        analysis_trace = environment.pop("_analysis_trace", {})
        gaps = self._gaps(sport, record, laps)
        if source_reported_laps > total_recorded_laps:
            gaps.append("stored device laps are incomplete; re-sync or re-import the source")
        detail = {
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
                "original_file_cached": isinstance(
                    record.data.get("original_fit_zip_sha256"), str
                ),
            },
            "quality_flags": list(record.quality_flags),
            "source_count": len(record.evidence),
            "data_gaps": gaps,
        }
        if _include_analysis_windows:
            detail["_analysis_windows"] = analysis_windows
            detail["_analysis_trace"] = analysis_trace
        return detail

    def analyze_session(
        self, record_id: str, *, aerobic_context: object = None,
    ) -> dict[str, object]:
        record = self._current("activity", record_id)
        detail = self.get_activity_detail(record_id, _include_analysis_windows=True)
        analysis_windows = detail.pop("_analysis_windows", [])
        analysis_trace = detail.pop("_analysis_trace", {})
        assert isinstance(analysis_trace, dict)
        assert isinstance(analysis_windows, list)
        metrics = detail["metrics"]
        assert isinstance(metrics, dict)
        sport = str(detail["sport"])
        duration = _number(metrics, "duration_min")
        distance = _number(metrics, "distance_m")
        summary = _performance_metrics(sport, duration, distance)
        raw_laps = detail["laps"]
        assert isinstance(raw_laps, list)
        lap_results = [
            {
                "index": lap["index"],
                "duration_min": lap.get("duration_min"),
                "distance_m": lap.get("distance_m"),
                **({"avg_hr": lap["avg_hr"]} if "avg_hr" in lap else {}),
                **({"avg_power_w": lap["avg_power_w"]} if "avg_power_w" in lap else {}),
                **({key: lap[key] for key in (
                    "elevation_gain_m", "elevation_loss_m", "avg_temperature_c"
                ) if key in lap}),
                **_performance_metrics(
                    sport,
                    _number(lap, "duration_min"),
                    _number(lap, "distance_m"),
                ),
            }
            for lap in raw_laps
        ]
        if sport == "triathlon":
            raw_gaps = detail["data_gaps"]
            assert isinstance(raw_gaps, list)
            raw_gaps.append(
                "segment disciplines and transitions are required; no overall pace is calculated"
            )
        detail_sync = detail["detail_sync"]
        assert isinstance(detail_sync, dict)
        if detail_sync.get("recorded_sample_count", 0):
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
        pacing = self._lap_pacing_pattern(
            sport,
            lap_results,
            quality_flags=record.quality_flags,
            truncated=bool(detail["laps_truncated"]),
            session_type=record.data.get("session_type"),
        )
        similar = self._similar_sessions(record, sport, summary)
        sections = self._analysis_sections(record, detail, summary, pacing, similar)
        execution = analyze_type_and_execution(
            sport=sport,
            recorded_type=record.data.get("session_type"),
            duration_min=duration,
            laps=lap_results,
            windows=analysis_windows,
            prior_duration_median=self._prior_duration_median(record, sport),
        )
        all_source_laps = record.data.get("laps")
        all_laps = [self._segment_metrics(row, sport, index)
                    for index, row in enumerate(all_source_laps, 1)] if isinstance(
                        all_source_laps, list) else []
        aerobic = analyze_aerobic_run(
            {**cast(dict[str, object], record.data),
             "lap_count": detail["source_reported_lap_count"]},
            all_laps, analysis_trace, execution, aerobic_context,
            quality_flags=record.quality_flags,
        )
        report = self._structured_report(
            record, detail, summary, lap_results, pacing, similar, sections, execution,
        )
        if aerobic is not None:
            aerobic["history_reference"] = aerobic_history(
                record, self.records.list_current(self.athlete_id, kind="activity"),
            )
            report_sections = cast(dict[str, dict[str, object]], report["sections"])
            report_sections["training_summary"]["core_dimensions"] = aerobic["core_dimensions"]
            report_sections["training_summary"]["core_dimension_order"] = (
                aerobic["core_dimension_order"]
            )
            report_sections["detailed_data_analysis"]["aerobic_run_analysis"] = aerobic
            report_sections["cause_analysis"]["aerobic_environment_constraints"] = (
                aerobic["limitations"]
            )
            report_sections["future_recommendations"]["evidence_bound_actions"] = (
                aerobic["next_actions"]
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

    def get_activity_segment_page(
        self, record_id: str, *, offset: int = 0, limit: int = 50
    ) -> dict[str, object]:
        """Review every recorded device lap through bounded, stable pages."""
        if offset < 0 or not 1 <= limit <= 100:
            raise ValueError("segment page offset or limit is invalid")
        record = self._current("activity", record_id)
        sport = normalize_sport(record.data.get("sport"))
        raw = record.data.get("laps")
        source_laps = raw if isinstance(raw, list) else []
        total = len(source_laps)
        end = min(offset + limit, total)
        context = self.context_reader.read(record) if self.context_reader else {}
        aligned = aligned_lap_environment(
            context, total_laps=total, indices=list(range(offset+1, end+1)),
        )
        segments: list[dict[str, object]] = []
        for position in range(offset, end):
            current = self._segment_metrics(source_laps[position], sport, position + 1)
            if position+1 in aligned:
                current["aligned_environment"] = aligned[position+1]
            previous = (
                self._segment_metrics(source_laps[position - 1], sport, position)
                if position > 0 else None
            )
            current["comparison_to_previous"] = self._segment_comparison(
                sport, current, previous, quality_flags=record.quality_flags
            )
            segments.append(current)
        reported = self._raw_lap_count(record)
        gaps = []
        if not isinstance(raw, list):
            gaps.append("recorded device laps are unavailable")
        if reported != total:
            gaps.append("source lap count differs from stored lap rows")
        if record.quality_flags:
            gaps.append("activity has quality flags; adjacent comparisons are withheld")
        return {
            "record_id": record_id,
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

    @staticmethod
    def _segment_metrics(raw: object, sport: str, index: int) -> dict[str, object]:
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
                value = _number(source, name)
                if value is not None:
                    row[target] = (
                        value / 60 if target == "duration_min" and name != target else value
                    )
                    break
        if "distance_m" not in row and (
            distance_km := _number(source, "distanceKm")
        ) is not None:
            row["distance_m"] = distance_km * 1000
        for name in ("avg_temperature_c", "avgTemperature", "averageTemperature"):
            if (temperature := _temperature(source, name)) is not None:
                row["avg_temperature_c"] = temperature
                break
        row.update(_performance_metrics(
            sport,
            cast(float | None, row.get("duration_min")),
            cast(float | None, row.get("distance_m")),
        ))
        gaps = []
        if "duration_min" not in row or "distance_m" not in row:
            gaps.append("lap duration or distance is unavailable")
        if gaps:
            row["data_gaps"] = gaps
        return row

    @staticmethod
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
            or distance <= 0 or prior_distance <= 0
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
            result["heart_rate_delta_bpm"] = round(
                float(heart_rate) - float(prior_heart_rate), 1
            )
        return result

    @staticmethod
    def _structured_report(
        record: CanonicalRecord,
        detail: dict[str, object],
        summary: dict[str, float],
        laps: list[dict[str, JsonValue]],
        pacing: dict[str, object],
        similar: dict[str, object],
        analysis: dict[str, object],
        execution: dict[str, object],
    ) -> dict[str, object]:
        """Provide a sport-aware report contract without manufacturing a coach conclusion."""
        sport = str(detail["sport"])
        raw_sport = record.data.get("sport")
        source_sport = (
            raw_sport.strip().lower().replace(" ", "_")
            if isinstance(raw_sport, str) else ""
        )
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
            pool_length = _number(record.data, "pool_length_m")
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
        return {
            "schema_version": "3.0",
            "section_order": list(_REPORT_SECTION_ORDER),
            "sport_module": {
                "variant": variant,
                "observed_metrics": {
                    key: value for key, value in sport_metrics.items() if key not in summary
                },
                "calculated_metrics": summary,
                "not_yet_analyzed_by_product": list(
                    _UNANALYZED_BY_VARIANT.get(variant, ())
                ),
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
                "unconfirmed_context": [
                    "training_purpose", "RPE", "pain", "environment", "fueling"
                ],
                "sample_series_analyzed": execution["segment_source"] == "fit_minute_windows",
                "sample_environment_windows_analyzed": (
                    isinstance(environment_context := detail.get("environment_context"), dict)
                    and environment_context.get("status") == "fit_time_windows"
                ),
            },
        }

    @staticmethod
    def _analysis_sections(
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
            "duration_min", "distance_m", "avg_speed_mps", "avg_power_w",
            "avg_cadence_rpm", "elevation_gain_m", "avg_temperature_c",
        )
        internal_keys = ("avg_hr", "max_hr", "training_load")
        external = {key: metrics[key] for key in external_keys if key in metrics}
        internal = {key: metrics[key] for key in internal_keys if key in metrics}
        speed_check: dict[str, object] | None = None
        duration = _number(metrics, "duration_min")
        distance = _number(metrics, "distance_m")
        device_speed = _number(metrics, "avg_speed_mps")
        if (summary and duration and distance and device_speed):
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
                ) if summary else None,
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
                "status": "recorded" if isinstance(session_type, str) and session_type
                else "not_recorded",
                "recorded_session_type": session_type if isinstance(session_type, str)
                else None,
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

    @staticmethod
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
        if isinstance(session_type, str) and session_type in {
            "quality", "interval", "recovery"
        }:
            return {**insufficient, "reason": "structured or recovery laps are not comparable"}
        if len(laps) < 4 or len(laps) % 2:
            return {**insufficient, "reason": "at least four paired laps are required"}
        distances = [_number(lap, "distance_m") for lap in laps]
        durations = [_number(lap, "duration_min") for lap in laps]
        if any(value is None or value <= 0 for value in (*distances, *durations)):
            return {**insufficient, "reason": "lap distance or duration is missing"}
        valid_distances = [float(value) for value in distances if value is not None]
        typical = median(valid_distances)
        if any(not 0.8 <= value / typical <= 1.2 for value in valid_distances):
            return {**insufficient, "reason": "lap distances differ by more than 20%"}
        values = [
            _performance_metrics(sport, duration, distance)[metric]
            for duration, distance in zip(durations, distances, strict=True)
        ]
        half = len(values) // 2
        first = median(values[:half])
        second = median(values[half:])
        paired_lap_observations: dict[str, dict[str, float]] = {}
        for field in ("avg_hr", "avg_power_w"):
            measurements = [_number(lap, field) for lap in laps]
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
                "second_half_metric_higher" if second > first
                else "second_half_metric_lower" if second < first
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

    def _similar_sessions(
        self,
        record: CanonicalRecord,
        sport: str,
        current_metrics: dict[str, float],
    ) -> dict[str, object]:
        """Describe prior sessions with similar exposure, without claiming fitness change."""
        metric = {
            "running": "pace_min_per_km",
            "cycling": "speed_km_per_hour",
            "swimming": "pace_min_per_100m",
        }.get(sport)
        duration = _number(record.data, "duration_min")
        distance = _number(record.data, "distance_m")
        empty: dict[str, object] = {
            "status": "insufficient",
            "sample_count": 0,
            "metric": metric,
            "current": current_metrics.get(metric) if metric else None,
            "median": None,
            "difference_percent": None,
            "evidence_ids": [],
            "limitations": ["effort, terrain and weather are not controlled"],
        }
        if metric is None or duration is None or distance is None or not current_metrics:
            return {**empty, "limitations": ["comparable sport, duration or distance unavailable"]}
        if record.quality_flags:
            return {**empty, "limitations": ["current activity has quality flags"]}
        source_names = {item.source for item in record.evidence}
        peers: list[tuple[CanonicalRecord, float]] = []
        for candidate in self.records.list_current(self.athlete_id, kind="activity"):
            if (
                candidate.record_id == record.record_id
                or candidate.quality_flags
                or {item.source for item in candidate.evidence} != source_names
                or not record.occurred_at - timedelta(days=180)
                <= candidate.occurred_at < record.occurred_at
                or normalize_sport(candidate.data.get("sport")) != sport
                or candidate.data.get("sport") != record.data.get("sport")
            ):
                continue
            candidate_duration = _number(candidate.data, "duration_min")
            candidate_distance = _number(candidate.data, "distance_m")
            if (
                candidate_duration is None
                or candidate_distance is None
                or not 0.8 <= candidate_duration / duration <= 1.2
                or not 0.8 <= candidate_distance / distance <= 1.2
            ):
                continue
            current_type = record.data.get("session_type")
            candidate_type = candidate.data.get("session_type")
            if current_type != candidate_type:
                continue
            value = _performance_metrics(sport, candidate_duration, candidate_distance)
            if metric in value:
                peers.append((candidate, value[metric]))
        peers.sort(key=lambda item: item[0].occurred_at, reverse=True)
        peers = peers[:20]
        if len(peers) < 3:
            return {
                **empty,
                "sample_count": len(peers),
                "evidence_ids": [item.record_id for item, _ in peers],
                "limitations": ["fewer than three comparable prior sessions"],
            }
        return {
            "status": "descriptive",
            "sample_count": len(peers),
            "metric": metric,
            "current": current_metrics[metric],
            "median": round(median(value for _, value in peers), 3),
            "difference_percent": round(
                (current_metrics[metric] / median(value for _, value in peers) - 1) * 100,
                2,
            ),
            "direction": (
                "current_metric_higher"
                if current_metrics[metric] > median(value for _, value in peers)
                else "current_metric_lower"
                if current_metrics[metric] < median(value for _, value in peers)
                else "no_median_difference"
            ),
            "evidence_ids": [item.record_id for item, _ in peers],
            "selection": (
                "up to 20 most recent, same source and sport; prior 180 days; "
                "duration and distance within 20%"
            ),
            "limitations": [
                "effort, terrain and weather are not controlled",
                "difference is current metric minus reference median; for pace, lower is faster",
                "this is not a threshold, fitness trend or race prediction",
            ],
        }

    def get_sport_baseline(self, sport: str, *, days: int = 90) -> dict[str, object]:
        if sport not in SPORTS or not 7 <= days <= 365:
            raise ValueError("sport or baseline window is invalid")
        start = self.now - timedelta(days=days)
        activities = [
            record
            for record in self.records.list_current(self.athlete_id, kind="activity")
            if start <= record.occurred_at <= self.now
            and normalize_sport(record.data.get("sport")) == sport
        ]
        activities.sort(key=lambda item: item.occurred_at, reverse=True)
        valid = [
            record
            for record in activities
            if not record.quality_flags
            and (_number(record.data, "duration_min") or 0) > 0
            and (_number(record.data, "distance_m") or 0) > 0
        ]
        key = {
            "running": "pace_min_per_km",
            "cycling": "speed_km_per_hour",
            "swimming": "pace_min_per_100m",
        }.get(sport)
        values = [
            _performance_metrics(
                sport,
                _number(record.data, "duration_min"),
                _number(record.data, "distance_m"),
            )
            for record in valid
        ]
        descriptive = {
            "median_duration_min": round(
                median(_number(item.data, "duration_min") or 0 for item in valid), 2
            ),
            "median_distance_m": round(
                median(_number(item.data, "distance_m") or 0 for item in valid), 2
            ),
        } if valid else {}
        if key and values:
            descriptive[key] = round(median(item[key] for item in values), 3)
        gaps = []
        if len(valid) < 3:
            gaps.append("fewer than three quality-checked sessions; baseline is insufficient")
        if len(valid) < len(activities):
            gaps.append("some sessions lacked distance/duration or had quality flags")
        if sport == "triathlon":
            gaps.append("triathlon legs are not combined into a single pace or speed baseline")
        return {
            "sport": sport,
            "window_days": days,
            "sample_count": len(valid),
            "total_sessions": len(activities),
            "status": "descriptive" if len(valid) >= 3 else "insufficient",
            "descriptive_metrics": descriptive,
            "evidence_ids": [item.record_id for item in valid[:50]],
            "latest_activity_at": activities[0].occurred_at.isoformat() if activities else None,
            "data_gaps": gaps,
            "interpretation": "observed history only; not a threshold or performance prediction",
        }

    def get_training_load_context(
        self, *, sport: str | None = None, end_date: date | None = None
    ) -> dict[str, object]:
        if sport is not None and sport not in SPORTS:
            raise ValueError("training load sport is invalid")
        today = self.now.astimezone(self.timezone).date()
        end_day = end_date or today
        if end_day > today:
            raise ValueError("training load end date is in the future")
        as_of = datetime.combine(end_day, time.max, tzinfo=self.timezone).astimezone(UTC)
        start_day = end_day - timedelta(days=27)
        acute_day = end_day - timedelta(days=6)
        start = datetime.combine(start_day, time.min, tzinfo=self.timezone).astimezone(UTC)
        acute_start = datetime.combine(acute_day, time.min, tzinfo=self.timezone).astimezone(UTC)
        activities = [
            record for record in self.records.list_current(self.athlete_id, kind="activity")
            if start <= record.occurred_at <= min(as_of, self.now)
        ]
        selected_sports = (sport,) if sport is not None else SPORTS
        rows = []
        for selected in selected_sports:
            history = [
                record for record in activities
                if normalize_sport(record.data.get("sport")) == selected
            ]
            if not history and sport is None:
                continue
            recent = [record for record in history if record.occurred_at >= acute_start]
            load = comparable_load_window(history, as_of=as_of, acute_start=acute_start)
            rows.append({
                "sport": selected,
                "sessions_7d": len(recent),
                "minutes_7d": round(sum(_number(r.data, "duration_min") or 0 for r in recent), 2),
                "distance_m_7d": round(sum(_number(r.data, "distance_m") or 0 for r in recent), 2),
                "sessions_28d": len(history),
                "load_method": load.method,
                "load_7d": load.acute,
                "load_28d_weekly_average": load.chronic_weekly,
                "load_ratio": load.ratio,
                "comparable_load_sessions": load.comparable_count,
                "data_gaps": list(load.gaps),
            })
        return {
            "window": {"start": start_day.isoformat(), "end": end_day.isoformat()},
            "sports": rows,
            "interpretation": (
                "Separate sports and score methods; a load ratio is descriptive context "
                "only and never an injury prediction or clearance to add training."
            ),
        }

    def get_sport_progress_context(
        self, *, sport: str | None = None, end_date: date | None = None
    ) -> dict[str, object]:
        """Six local-time weeks of observed exposure, without inferring fitness or readiness."""
        if sport is not None and sport not in SPORTS:
            raise ValueError("progress sport is invalid")
        today = self.now.astimezone(self.timezone).date()
        end_day = end_date or today
        if end_day > today:
            raise ValueError("progress end date is in the future")
        start_day = end_day - timedelta(days=41)
        activities = [
            record for record in self.records.list_current(self.athlete_id, kind="activity")
            if start_day <= record.occurred_at.astimezone(self.timezone).date() <= end_day
            and record.occurred_at <= self.now
        ]
        selected_sports = (sport,) if sport is not None else SPORTS
        rows: list[dict[str, object]] = []
        for selected in selected_sports:
            history = [
                record for record in activities
                if normalize_sport(record.data.get("sport")) == selected
            ]
            if not history and sport is None:
                continue
            weeks: list[dict[str, object]] = []
            for index in range(6):
                week_start = start_day + timedelta(days=index * 7)
                week_end = week_start + timedelta(days=6)
                observed = [
                    record for record in history
                    if week_start <= record.occurred_at.astimezone(self.timezone).date()
                    <= week_end
                ]
                usable = [record for record in observed if not record.quality_flags]
                duration_values = [
                    value for record in usable
                    if (value := _number(record.data, "duration_min")) is not None
                ]
                distance_values = [
                    value for record in usable
                    if (value := _number(record.data, "distance_m")) is not None
                ]
                weeks.append({
                    "start": week_start.isoformat(),
                    "end": week_end.isoformat(),
                    "sessions": len(observed),
                    "quality_checked_sessions": len(usable),
                    "duration_min": round(sum(duration_values), 2),
                    "duration_coverage": len(duration_values),
                    "distance_m": round(sum(distance_values), 2),
                    "distance_coverage": len(distance_values),
                    "evidence_ids": [record.record_id for record in observed[:20]],
                    "evidence_truncated": len(observed) > 20,
                })
            first = sum(cast(float, week["duration_min"]) for week in weeks[:3])
            last = sum(cast(float, week["duration_min"]) for week in weeks[3:])
            complete = all(
                week["duration_coverage"] == week["sessions"] for week in weeks
            )
            gaps = []
            if not complete:
                gaps.append("some sessions lack usable duration or have quality flags")
            if any(week["sessions"] == 0 for week in weeks):
                gaps.append("empty weeks may mean rest or incomplete sync; verify source coverage")
            if end_day == today:
                gaps.append("current day may be incomplete")
            if selected == "triathlon":
                gaps.append("multisport distance is not comparable to single-sport distance")
            rows.append({
                "sport": selected,
                "weeks": weeks,
                "first_21d_duration_min": round(first, 2),
                "last_21d_duration_min": round(last, 2),
                "duration_change_percent": (
                    round((last - first) / first * 100, 1)
                    if first > 0 and complete else None
                ),
                "fitness_trend": "not_determined",
                "data_gaps": gaps,
            })
        return {
            "window": {"start": start_day.isoformat(), "end": end_day.isoformat()},
            "sports": rows,
            "interpretation": (
                "Six rolling seven-day exposure windows, not calendar weeks. "
                "Duration change is descriptive, not fitness progress, overload, "
                "injury risk, or permission to add training. Compare standardized "
                "performance and recovery separately before making a decision."
            ),
        }

    def compare_plan_actual(
        self, plan_id: str, session_id: str, activity_id: str
    ) -> dict[str, object]:
        plan = next(
            (
                item
                for item in self.records.list_current(self.athlete_id, kind="training-plan")
                if str(item.data.get("plan_id")) == plan_id
            ),
            None,
        )
        if plan is None:
            raise ValueError("current training-plan record not found")
        raw_sessions = plan.data.get("sessions")
        if not isinstance(raw_sessions, list):
            raise ValueError("plan sessions are unavailable")
        session = next(
            (
                item
                for item in raw_sessions
                if isinstance(item, dict) and str(item.get("session_id")) == session_id
            ),
            None,
        )
        if session is None:
            raise ValueError("planned session not found")
        activity = self._current("activity", activity_id)
        planned_sport = normalize_sport(session.get("sport"))
        actual_sport = normalize_sport(activity.data.get("sport"))
        planned_duration = session.get("duration_min")
        actual_duration = _number(activity.data, "duration_min")
        planned_distance = session.get("distance_m")
        actual_distance = _number(activity.data, "distance_m")
        planned_day = str(session.get("session_date"))
        actual_day = activity.occurred_at.astimezone(self.timezone).date().isoformat()
        delta = (
            round(actual_duration - float(planned_duration), 2)
            if isinstance(planned_duration, (int, float))
            and not isinstance(planned_duration, bool)
            and actual_duration is not None
            else None
        )
        distance_delta = (
            round(actual_distance - float(planned_distance), 2)
            if isinstance(planned_distance, (int, float))
            and not isinstance(planned_distance, bool)
            and actual_distance is not None
            else None
        )
        gaps = []
        if actual_duration is None:
            gaps.append("actual duration unavailable")
        if actual_distance is None:
            gaps.append("actual distance unavailable")
        if planned_sport == "other" or actual_sport == "other":
            gaps.append("sport identity is not normalized")
        return {
            "plan_id": plan_id,
            "session_id": session_id,
            "activity_id": activity_id,
            "planned": {
                "date": planned_day,
                "sport": planned_sport,
                "duration_min": planned_duration,
                "distance_m": planned_distance,
                "intensity": session.get("intensity"),
            },
            "actual": {
                "date": actual_day,
                "sport": actual_sport,
                "duration_min": actual_duration,
                "distance_m": actual_distance,
            },
            "same_day": planned_day == actual_day,
            "same_sport": planned_sport == actual_sport and planned_sport != "other",
            "duration_delta_min": delta,
            "distance_delta_m": distance_delta,
            "quality_flags": list(activity.quality_flags),
            "data_gaps": gaps,
            "interpretation": (
                "descriptive comparison only; completion, effort and reason require user feedback"
            ),
        }

    @staticmethod
    def _raw_lap_count(record: CanonicalRecord) -> int:
        count = record.data.get("lap_count")
        if type(count) is int and count >= 0:
            return count
        laps = record.data.get("laps")
        return len(laps) if isinstance(laps, list) else 0

    def _prior_duration_median(
        self, record: CanonicalRecord, sport: str
    ) -> float | None:
        durations = [
            duration
            for previous in self.records.list_current(self.athlete_id, kind="activity")
            if previous.record_id != record.record_id
            and previous.occurred_at < record.occurred_at
            and previous.occurred_at >= record.occurred_at - timedelta(days=180)
            and normalize_sport(previous.data.get("sport")) == sport
            if (duration := _number(previous.data, "duration_min")) is not None
            and duration > 0
        ]
        return round(median(durations), 2) if len(durations) >= 3 else None

    def _environment_context(
        self, record: CanonicalRecord, *, include_analysis_windows: bool = False
    ) -> dict[str, object]:
        """Read a verified cached FIT artifact when available; keep output bounded."""
        raw_laps = record.data.get("laps")
        lap_rows = [
            {"index": index, **{
                key: value for key in (
                    "elevation_gain_m", "elevation_loss_m", "avg_temperature_c"
                ) if (value := (
                    _temperature(lap, key) if key == "avg_temperature_c"
                    else _number(lap, key)
                )) is not None
            }}
            for index, lap in enumerate(raw_laps[:_MAX_LAPS], start=1)
            if isinstance(lap, dict)
        ] if isinstance(raw_laps, list) else []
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
        if self.context_reader is None:
            return result
        context = self.context_reader.read(record)
        if include_analysis_windows:
            result["_analysis_trace"] = {key: context[key] for key in (
                "analysis_intervals", "lap_intervals", "intervals_truncated", "trace_quality_flags",
            ) if key in context}
        windows = context.get("windows")
        if not isinstance(windows, list) or not windows:
            return result
        if include_analysis_windows:
            result["_analysis_windows"] = windows
        useful = [
            (index, row) for index, row in enumerate(windows)
            if isinstance(row, dict) and any(key in row for key in (
                "net_grade_percent_estimate", "recorded_grade_percent_median",
                "device_temperature_c_median",
            ))
        ]
        if not useful:
            return result
        selected = {useful[0][0], useful[-1][0], useful[len(useful) // 2][0]}
        for key in (
            "net_grade_percent_estimate", "recorded_grade_percent_median",
            "device_temperature_c_median",
        ):
            available = [(index, row[key]) for index, row in useful if key in row]
            if available:
                selected.add(min(available, key=lambda item: item[1])[0])
                selected.add(max(available, key=lambda item: item[1])[0])
        selected.update(index for index, _ in useful[:3])
        selected.update(index for index, _ in useful[-3:])
        result.update({
            "status": "fit_time_windows",
            "source": context.get("source"),
            "window_minutes": context.get("window_minutes"),
            "recorded_sample_count": context.get("recorded_sample_count"),
            "time_windows": [windows[index] for index in sorted(selected)[:12]],
            "time_window_count": len(windows),
            "time_windows_truncated": context.get("windows_truncated", False),
        })
        return result

    @staticmethod
    def _laps(record: CanonicalRecord) -> list[dict[str, JsonValue]]:
        raw = record.data.get("laps")
        if not isinstance(raw, list):
            return []
        selected: list[dict[str, JsonValue]] = []
        for index, lap in enumerate(raw[:_MAX_LAPS], start=1):
            if not isinstance(lap, dict):
                continue
            selected.append(cast(
                dict[str, JsonValue],
                EndurancePerformanceService._segment_metrics(
                    lap, normalize_sport(record.data.get("sport")), index
                ),
            ))
        return selected

    @staticmethod
    def _gaps(
        sport: str, record: CanonicalRecord, laps: list[dict[str, JsonValue]]
    ) -> list[str]:
        gaps = []
        if sport == "other":
            gaps.append("sport type unrecognized")
        if _number(record.data, "duration_min") is None:
            gaps.append("duration unavailable")
        if _number(record.data, "distance_m") is None:
            gaps.append("distance unavailable")
        if not laps:
            gaps.append("lap or interval details unavailable")
        if record.data.get("detail_status") == "partial":
            gaps.append("some Garmin activity detail sections unavailable")
        if sport == "cycling" and _number(record.data, "avg_power_w") is None:
            gaps.append("cycling power unavailable")
        if sport == "swimming" and record.data.get("pool_length_m") is None:
            gaps.append("pool length or open-water context unavailable")
        return gaps
