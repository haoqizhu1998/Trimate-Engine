"""Narrow JSON-RPC tool schemas and validation for product capabilities."""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import date, datetime
from pathlib import Path

from athlete_growth.interfaces.host import calibration as calibration_host
from athlete_growth.interfaces.host import capabilities as host
from athlete_growth.interfaces.host import execution as execution_host
from athlete_growth.interfaces.host import growth as growth_host
from athlete_growth.interfaces.host import memory as memory_host
from athlete_growth.interfaces.host import method_knowledge as method_host
from athlete_growth.interfaces.host import periodic as periodic_host
from athlete_growth.interfaces.host import preferences as preference_host
from athlete_growth.interfaces.host import running_form as running_form_host
from athlete_growth.interfaces.host import tools as operations
from athlete_growth.interfaces.host.catalog import capability_catalog
from athlete_growth.interfaces.mcp.registry import (
    TOOL_SPECS,
)


def call_tool(name: str, arguments: Mapping[str, object], data_home: Path) -> dict[str, object]:
    spec = TOOL_SPECS[name]
    _, properties, required, _ = spec
    if set(arguments) - set(properties) or set(required) - set(arguments):
        raise ValueError("unsupported or missing tool argument")
    if name == "get_method_context":
        related = arguments.get("related_queries", [])
        if (not isinstance(related, list) or len(related) > 3
                or any(not isinstance(item, str) or not 1 <= len(item.strip()) <= 200
                       for item in related)):
            raise ValueError("invalid method-context query or bounds")
        return method_host.method_context(
            _str(arguments, "query"), related_queries=tuple(str(q) for q in related),
            topic=_str(arguments, "topic") if "topic" in arguments else None,
            max_chars=_optional_int(arguments, "max_chars", 12000),
            limit=_optional_int(arguments, "limit", 5),
        )
    if name == "get_runtime_status":
        from athlete_growth.interfaces.host.runtime_status import runtime_status
        return runtime_status()
    if name == "get_device_connection_status":
        return operations.device_connection_status(data_home)
    if name == "get_capability_catalog":
        return capability_catalog()
    if name == "get_onboarding_status":
        return host.onboarding_status(data_home)
    if name == "get_profile_summary":
        return host.profile_summary(data_home)
    if name == "list_activities":
        return host.activities(
            data_home,
            limit=_optional_int(arguments, "limit", 10),
            on=date.fromisoformat(_str(arguments, "date")) if "date" in arguments else None,
            day=_str(arguments, "day") if "day" in arguments else None,
        )
    if name == "get_data_quality":
        return host.data_quality(data_home)
    if name == "list_training_plans":
        return host.training_plans(data_home, limit=_optional_int(arguments, "limit", 5))
    if name == "list_growth_history":
        return host.growth_history(data_home, limit=_optional_int(arguments, "limit", 10))
    if name == "get_activity_detail":
        return host.activity_detail(data_home, _str(arguments, "record_id"))
    if name == "analyze_session":
        return host.session_analysis(data_home, _str(arguments, "record_id"),
                                     aerobic_context=arguments.get("aerobic_context"))
    if name == "get_activity_segment_page":
        return host.activity_segment_page(
            data_home,
            _str(arguments, "record_id"),
            offset=_optional_int(arguments, "offset", 0),
            limit=_optional_int(arguments, "limit", 50),
        )
    if name == "get_sport_baseline":
        return host.sport_baseline(
            data_home,
            _str(arguments, "sport"),
            days=_optional_int(arguments, "days", 90),
        )
    if name == "get_sport_calibration":
        return calibration_host.get_sport_calibration(data_home, _str(arguments, "sport"))
    if name in {"preview_sport_calibration", "confirm_sport_calibration"}:
        sport = _str(arguments, "sport")
        value = _number(arguments, "value")
        tested_on = _date(arguments, "tested_on")
        protocol = _str(arguments, "protocol")
        source_activity_id = (
            _str(arguments, "source_activity_id") if "source_activity_id" in arguments else None
        )
        if name == "preview_sport_calibration":
            return calibration_host.preview_sport_calibration(
                data_home, sport, value, tested_on, protocol, source_activity_id
            )
        return calibration_host.confirm_sport_calibration(
            data_home, sport, value, tested_on, protocol,
            _str(arguments, "preview_hash"), source_activity_id,
        )
    if name == "get_training_load_context":
        return host.training_load_context(
            data_home,
            sport=_str(arguments, "sport") if "sport" in arguments else None,
            end_date=_date(arguments, "end_date") if "end_date" in arguments else None,
        )
    if name == "get_sport_progress_context":
        return host.sport_progress_context(
            data_home,
            sport=_str(arguments, "sport") if "sport" in arguments else None,
            end_date=_date(arguments, "end_date") if "end_date" in arguments else None,
        )
    if name == "get_recent_check_ins":
        return host.recent_check_ins(data_home, days=_optional_int(arguments, "days", 28))
    if name in {"get_periodic_training_summary", "render_periodic_training_poster"}:
        cycle = _str(arguments, "cycle_type")
        anchor = _date(arguments, "anchor_date") if "anchor_date" in arguments else None
        if name == "get_periodic_training_summary":
            return periodic_host.periodic_summary(data_home, cycle, anchor)
        return periodic_host.periodic_poster(data_home, cycle, anchor)
    if name in {"preview_training_memory", "confirm_training_memory"}:
        fields = arguments["fields"]
        if not isinstance(fields, dict) or len(fields) > 10:
            raise ValueError("memory fields are invalid")
        kind = _str(arguments, "kind")
        occurred_at = _datetime(arguments, "occurred_at")
        if name == "preview_training_memory":
            return memory_host.preview_training_memory(data_home, kind, occurred_at, fields)
        return memory_host.confirm_training_memory(
            data_home, kind, occurred_at, fields, _str(arguments, "preview_hash")
        )
    if name == "list_training_memory":
        return memory_host.list_training_memory(
            data_home,
            days=_optional_int(arguments, "days", 28),
            limit=_optional_int(arguments, "limit", 30),
        )
    if name == "get_training_preferences":
        return preference_host.get_training_preferences(data_home)
    if name in {"preview_training_preferences", "confirm_training_preferences"}:
        changes = arguments["changes"]
        if not isinstance(changes, dict):
            raise ValueError("training preference fields are invalid")
        if name == "preview_training_preferences":
            return preference_host.preview_training_preferences(data_home, changes)
        return preference_host.confirm_training_preferences(
            data_home, changes, _str(arguments, "preview_hash")
        )
    if name == "get_running_form_runtime":
        return running_form_host.runtime_status(data_home)
    if name == "start_running_form_analysis":
        return running_form_host.start_analysis(data_home, _str(arguments, "job_id"))
    if name == "get_running_form_job":
        return running_form_host.get_job(data_home, _str(arguments, "job_id"))
    if name == "get_running_form_contact_sheet":
        return running_form_host.get_contact_sheet(data_home, _str(arguments, "job_id"))
    if name == "compare_plan_actual":
        return host.plan_actual_comparison(
            data_home,
            _str(arguments, "plan_id"),
            _str(arguments, "session_id"),
            _str(arguments, "activity_id"),
        )
    if name == "list_plan_execution":
        return execution_host.list_plan_execution(data_home, _str(arguments, "plan_id"))
    if name in {"preview_plan_execution", "confirm_plan_execution"}:
        plan_id = _str(arguments, "plan_id")
        session_id = _str(arguments, "session_id")
        status = _str(arguments, "status")
        activity_id = _str(arguments, "activity_id") if "activity_id" in arguments else None
        rpe = _int(arguments, "rpe") if "rpe" in arguments else None
        pain_after = _int(arguments, "pain_after") if "pain_after" in arguments else None
        reason = _str(arguments, "reason") if "reason" in arguments else None
        if name == "preview_plan_execution":
            return execution_host.preview_plan_execution(
                data_home, plan_id=plan_id, session_id=session_id, status=status,
                activity_id=activity_id, rpe=rpe, pain_after=pain_after, reason=reason,
            )
        return execution_host.confirm_plan_execution(
            data_home, plan_id=plan_id, session_id=session_id, status=status,
            preview_hash=_str(arguments, "preview_hash"), activity_id=activity_id,
            rpe=rpe, pain_after=pain_after, reason=reason,
        )
    if name in {"preview_check_in", "confirm_check_in"}:
        values: dict[str, object] = {
            "occurred_at": _datetime(arguments, "occurred_at"),
            "fatigue": _int(arguments, "fatigue"),
            "soreness": _int(arguments, "soreness"),
            "pain": _int(arguments, "pain"),
            "mood": _int(arguments, "mood"),
            "motivation": _int(arguments, "motivation"),
            "illness": _bool(arguments, "illness"),
            "rpe": _int(arguments, "rpe") if "rpe" in arguments else None,
            "work_stress": _optional_int(arguments, "work_stress", 0),
            "travel": _bool(arguments, "travel") if "travel" in arguments else False,
            "alcohol": _bool(arguments, "alcohol") if "alcohol" in arguments else False,
        }
        if name == "preview_check_in":
            return host.preview_check_in(data_home, **values)  # type: ignore[arg-type]
        return host.confirm_check_in(
            data_home, preview_hash=_str(arguments, "preview_hash"), **values
        )
    if name == "assess_return_to_training":
        return host.assess_return_to_training(
            body_area=_str(arguments, "body_area"),
            started_on=_date(arguments, "started_on"),
            pain=_int(arguments, "pain"),
            swelling=_bool(arguments, "swelling"),
            normal_daily_function=_bool(arguments, "normal_daily_function"),
            stable_days=_int(arguments, "stable_days"),
            worsened_during_or_after=_bool(arguments, "worsened_during_or_after")
            if "worsened_during_or_after" in arguments else None,
            pain_next_day=_int(arguments, "pain_next_day")
            if "pain_next_day" in arguments else None,
        )
    if name == "preview_fueling_plan":
        return host.preview_fueling_plan(
            weight_kg=_number(arguments, "weight_kg"),
            duration_min=_int(arguments, "duration_min"),
            intensity=_str(arguments, "intensity"),
            is_race=_bool(arguments, "is_race"),
            temperature_c=_number(arguments, "temperature_c")
            if "temperature_c" in arguments
            else None,
            sweat_rate_ml_per_hour=_int(arguments, "sweat_rate_ml_per_hour")
            if "sweat_rate_ml_per_hour" in arguments
            else None,
            rehearsed_fluid_ml_per_hour=_int(arguments, "rehearsed_fluid_ml_per_hour")
            if "rehearsed_fluid_ml_per_hour" in arguments else None,
            rehearsed_sodium_mg_per_hour=_int(arguments, "rehearsed_sodium_mg_per_hour")
            if "rehearsed_sodium_mg_per_hour" in arguments else None,
            preferences=_string_tuple(arguments, "preferences"),
            allergies=_string_tuple(arguments, "allergies"),
        )
    if name == "preview_planned_fueling":
        return host.preview_planned_fueling(
            data_home,
            plan_id=_str(arguments, "plan_id"),
            session_id=_str(arguments, "session_id"),
            weight_kg=_number(arguments, "weight_kg") if "weight_kg" in arguments else None,
            temperature_c=_number(arguments, "temperature_c")
            if "temperature_c" in arguments else None,
            rehearsed_fluid_ml_per_hour=_int(arguments, "rehearsed_fluid_ml_per_hour")
            if "rehearsed_fluid_ml_per_hour" in arguments else None,
            rehearsed_sodium_mg_per_hour=_int(arguments, "rehearsed_sodium_mg_per_hour")
            if "rehearsed_sodium_mg_per_hour" in arguments else None,
        )
    if name == "preview_fueling_logistics":
        raw_times = arguments["opportunity_times_min"]
        if not isinstance(raw_times, list) or len(raw_times) > 60:
            raise ValueError("fueling opportunities are invalid")
        if any(type(item) is not int for item in raw_times):
            raise ValueError("fueling opportunities are invalid")
        return host.preview_fueling_logistics(
            duration_min=_int(arguments, "duration_min"),
            declared_tested_carbs_g_per_hour=_number(arguments, "declared_tested_carbs_g_per_hour"),
            carbs_per_serving_g=_number(arguments, "carbs_per_serving_g"),
            available_servings=_int(arguments, "available_servings"),
            opportunity_times_min=raw_times,
        )
    if name == "preview_race_strategy":
        return host.preview_race_strategy(
            sport=_str(arguments, "sport"),
            event_name=_str(arguments, "event_name"),
            event_date=_date(arguments, "event_date"),
            distance_km=_number(arguments, "distance_km"),
            target_finish_min=_number(arguments, "target_finish_min"),
            elevation_gain_m=_number(arguments, "elevation_gain_m")
            if "elevation_gain_m" in arguments
            else 0.0,
            location=_str(arguments, "location") if "location" in arguments else "",
            temperature_c=_number(arguments, "temperature_c")
            if "temperature_c" in arguments
            else None,
            wind_kph=_number(arguments, "wind_kph") if "wind_kph" in arguments else None,
            timezone_shift_hours=_number(arguments, "timezone_shift_hours")
            if "timezone_shift_hours" in arguments
            else 0.0,
        )
    if name == "preview_race_segments":
        raw_segments = arguments["segments"]
        if not isinstance(raw_segments, list) or not 1 <= len(raw_segments) <= 5:
            raise ValueError("race segments are invalid")
        segments: list[dict[str, object]] = []
        for segment in raw_segments:
            if not isinstance(segment, dict) or set(segment) - {
                "sport",
                "distance_km",
                "target_duration_min",
            }:
                raise ValueError("race segments are invalid")
            if "sport" not in segment or "target_duration_min" not in segment:
                raise ValueError("race segments are invalid")
            segments.append(segment)
        course_context = arguments.get("course_context")
        fueling = arguments.get("fueling")
        if course_context is not None and not isinstance(course_context, dict):
            raise ValueError("course context is invalid")
        if fueling is not None and not isinstance(fueling, dict):
            raise ValueError("fueling fields are invalid")
        return host.preview_race_segments(
            event_name=_str(arguments, "event_name"),
            event_date=_date(arguments, "event_date"),
            sport=_str(arguments, "sport"),
            segments=segments,
            course_context=course_context,
            fueling=fueling,
        )
    if name == "analyze_response_samples":
        raw = arguments["samples"]
        if not isinstance(raw, list) or not 3 <= len(raw) <= 100:
            raise ValueError("provide 3 to 100 sample pairs")
        samples: list[tuple[float, float]] = []
        for pair in raw:
            if not isinstance(pair, list) or len(pair) != 2:
                raise ValueError("each sample must contain two numbers")
            samples.append((_finite_number(pair[0]), _finite_number(pair[1])))
        return host.analyze_response_samples(
            stimulus_name=_str(arguments, "stimulus_name"),
            outcome_name=_str(arguments, "outcome_name"),
            samples=samples,
        )
    if name == "get_growth_profile":
        return growth_host.get_growth_profile(data_home)
    if name == "preview_training_decision":
        return growth_host.preview_training_decision(data_home)
    if name == "confirm_training_decision":
        return growth_host.confirm_training_decision(
            data_home, _str(arguments, "preview_hash"), _str(arguments, "selected_option")
        )
    if name == "list_training_decisions":
        return growth_host.list_training_decisions(data_home, _optional_int(arguments, "limit", 10))
    if name == "record_decision_outcome":
        return growth_host.record_decision_outcome(
            data_home,
            decision_id=_str(arguments, "decision_id"),
            expected_revision=_int(arguments, "expected_revision"),
            completed=_bool(arguments, "completed"),
            effect=_str(arguments, "effect"),
            pain_after=_int(arguments, "pain_after") if "pain_after" in arguments else None,
            note=_optional_note(arguments),
        )
    if name == "confirm_growth_adaptation":
        return growth_host.confirm_growth_adaptation(data_home, _str(arguments, "adaptation_id"))
    if name == "revoke_growth_adaptation":
        return growth_host.revoke_growth_adaptation(data_home)
    if name == "mark_notification_read":
        return operations.read_notification(data_home, _str(arguments, "notification_id"))
    if name == "run_sync_now":
        return operations.run_automation_once(data_home, force=True)
    if name == "query_device_source":
        return operations.query_device_source(
            data_home, source=_str(arguments, "source"),
            start=date.fromisoformat(_str(arguments, "start_date")),
            end=date.fromisoformat(_str(arguments, "end_date")),
        )
    raise ValueError("unknown capability tool")


def _str(arguments: Mapping[str, object], key: str) -> str:
    value = arguments[key]
    if not isinstance(value, str) or not value.strip() or len(value) > 1000:
        raise ValueError(f"{key} must be nonempty text")
    return value


def _optional_note(arguments: Mapping[str, object]) -> str:
    value = arguments.get("note", "")
    if not isinstance(value, str) or len(value) > 300:
        raise ValueError("note must be text of at most 300 characters")
    return value


def _int(arguments: Mapping[str, object], key: str) -> int:
    value = arguments[key]
    if type(value) is not int:
        raise ValueError(f"{key} must be an integer")
    return value


def _optional_int(arguments: Mapping[str, object], key: str, default: int) -> int:
    return _int(arguments, key) if key in arguments else default


def _bool(arguments: Mapping[str, object], key: str) -> bool:
    value = arguments[key]
    if type(value) is not bool:
        raise ValueError(f"{key} must be a boolean")
    return value


def _finite_number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("expected a finite number")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("expected a finite number")
    return result


def _number(arguments: Mapping[str, object], key: str) -> float:
    return _finite_number(arguments[key])


def _date(arguments: Mapping[str, object], key: str) -> date:
    return date.fromisoformat(_str(arguments, key))


def _datetime(arguments: Mapping[str, object], key: str) -> datetime:
    return datetime.fromisoformat(_str(arguments, key))


def _string_tuple(arguments: Mapping[str, object], key: str) -> tuple[str, ...]:
    value = arguments.get(key, [])
    if (
        not isinstance(value, list)
        or len(value) > 20
        or any(not isinstance(item, str) or len(item) > 100 for item in value)
    ):
        raise ValueError(f"{key} must be a short list of text")
    return tuple(value)
