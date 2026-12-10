"""Arithmetic preview of user-supplied endurance race segment targets."""

from __future__ import annotations

import math
from datetime import date

from athlete_growth.application.nutrition.logistics import preview_fueling_logistics

_SPORTS = {"running", "cycling", "swimming", "triathlon"}
_FOCUS = {
    "swimming": (
        "Use a rehearsed start effort and settle breathing after contact.",
        "Check navigation and course markers; GPS pace may be unreliable in open water.",
        "Prepare the exit and transition routine without assuming a fixed T1 time.",
    ),
    "cycling": (
        "Settle into a rehearsed effort; target average speed is sensitive to wind and terrain.",
        "Check course-specific effort, equipment and actual fueling access.",
        "For triathlon, protect the ability to start the run as rehearsed.",
    ),
    "running": (
        "Avoid an untested fast start; in triathlon, use practiced off-bike pacing.",
        "Compare effort with conditions and planned fueling opportunities.",
        "Adjust the target if conditions or symptoms make the original plan unsuitable.",
    ),
    "transition": (
        "Rehearse the equipment order and actual route before race day.",
        "Follow event-specific mount, dismount and equipment rules.",
    ),
}


def _positive(value: object, maximum: float, message: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(message)
    numeric = float(value)
    if not math.isfinite(numeric) or not 0 < numeric <= maximum:
        raise ValueError(message)
    return numeric


def preview_race_segments(
    *,
    event_name: str,
    event_date: date,
    sport: str,
    segments: list[dict[str, object]],
    course_context: dict[str, object] | None = None,
    fueling: dict[str, object] | None = None,
) -> dict[str, object]:
    if not event_name.strip() or len(event_name) > 200:
        raise ValueError("event name is invalid")
    if sport not in _SPORTS or not 1 <= len(segments) <= 5:
        raise ValueError("race segments are invalid")
    expected = (
        ["swimming", "transition", "cycling", "transition", "running"]
        if sport == "triathlon"
        else [sport]
    )
    if [segment.get("sport") for segment in segments] != expected:
        raise ValueError("race segments do not match event sport")
    allowed_context = {
        "temperature_c": (-40, 60),
        "water_temperature_c": (-2, 40),
        "wind_kph": (0, 200),
        "bike_elevation_gain_m": (0, 10000),
        "run_elevation_gain_m": (0, 10000),
    }
    if course_context is not None and not isinstance(course_context, dict):
        raise ValueError("course context is invalid")
    context: dict[str, float] = {}
    for key, value in (course_context or {}).items():
        if key not in allowed_context:
            raise ValueError("course context field is invalid")
        lower, upper = allowed_context[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("course context value is invalid")
        numeric = float(value)
        if not math.isfinite(numeric) or not lower <= numeric <= upper:
            raise ValueError("course context value is invalid")
        context[key] = numeric
    result = []
    total = 0.0
    for index, segment in enumerate(segments, start=1):
        segment_sport = str(segment["sport"])
        duration = _positive(
            segment.get("target_duration_min"), 10080, "race segment target is invalid"
        )
        distance = segment.get("distance_km")
        if segment_sport == "transition":
            if distance is not None:
                raise ValueError("transition must not have distance")
            metrics: dict[str, float] = {}
        else:
            distance = _positive(distance, 10000, "race segment distance is invalid")
            metrics = {
                "running": {"pace_min_per_km": round(duration / distance, 3)},
                "cycling": {"speed_km_per_hour": round(distance / (duration / 60), 3)},
                "swimming": {"pace_min_per_100m": round(duration / (distance * 10), 3)},
            }[segment_sport]
        total += duration
        result.append(
            {
                "index": index,
                "sport": segment_sport,
                "distance_km": distance,
                "target_duration_min": duration,
                "derived_target": metrics,
                "cumulative_target_min": round(total, 2),
                "execution_focus": list(_FOCUS[segment_sport]),
            }
        )
    considerations = []
    if "temperature_c" in context:
        considerations.append(
            "Declared air temperature may affect pacing and fluid access; verify near race day"
        )
    if "wind_kph" in context or "bike_elevation_gain_m" in context:
        considerations.append(
            "Cycling average-speed target is not transferable across wind and terrain"
        )
    if "water_temperature_c" in context:
        considerations.append(
            "Verify organizer wetsuit rules and rehearse the selected swim equipment"
        )
    if sport == "triathlon":
        considerations.append(
            "Rehearse T1, T2 and the first minutes of running after cycling"
        )
    fueling_review = None
    if fueling is not None:
        if not isinstance(fueling, dict):
            raise ValueError("fueling fields are invalid")
        required = {
            "declared_tested_carbs_g_per_hour", "carbs_per_serving_g",
            "available_servings", "opportunity_times_min",
        }
        if set(fueling) != required:
            raise ValueError("fueling fields are invalid")
        raw_times = fueling["opportunity_times_min"]
        if not isinstance(raw_times, list):
            raise ValueError("fueling opportunities are invalid")
        eligible_times: list[int] = []
        excluded_times: list[int] = []
        for minute in raw_times:
            if type(minute) is not int or not 0 < minute <= total:
                raise ValueError("fueling opportunities are invalid")
            phase_start = 0.0
            phase = None
            for segment in result:
                if phase_start < minute <= segment["cumulative_target_min"]:
                    phase = segment["sport"]
                    break
                phase_start = segment["cumulative_target_min"]
            if phase in {"swimming", "transition"}:
                excluded_times.append(minute)
            else:
                eligible_times.append(minute)
        if raw_times != sorted(set(raw_times)):
            raise ValueError("fueling opportunities are invalid")
        carb_rate = fueling["declared_tested_carbs_g_per_hour"]
        carbs_per_serving = fueling["carbs_per_serving_g"]
        available_servings = fueling["available_servings"]
        if (
            isinstance(carb_rate, bool) or not isinstance(carb_rate, (int, float))
            or isinstance(carbs_per_serving, bool)
            or not isinstance(carbs_per_serving, (int, float))
            or type(available_servings) is not int
        ):
            raise ValueError("fueling fields are invalid")
        if total > 1440:
            raise ValueError("fueling preview supports races up to 24 hours")
        fueling_review = preview_fueling_logistics(
            duration_min=math.ceil(total),
            declared_tested_carbs_g_per_hour=carb_rate,
            carbs_per_serving_g=carbs_per_serving,
            available_servings=available_servings,
            opportunity_times_min=eligible_times,
        )
        fueling_review["excluded_swim_or_transition_opportunities_min"] = excluded_times
        if excluded_times:
            data_gaps = fueling_review["data_gaps"]
            assert isinstance(data_gaps, list)
            data_gaps.append(
                "Swim and transition opportunities were not counted as accessible servings"
            )
    return {
        "event_name": event_name.strip(),
        "event_date": event_date.isoformat(),
        "sport": sport,
        "segments": result,
        "total_target_min": round(total, 2),
        "target_source": "user supplied; unverified",
        "execution_considerations": considerations,
        "course_context": {"source": "user supplied; unverified", "values": context},
        "fueling_review": fueling_review,
        "data_gaps": [
            "Targets are arithmetic only; current ability, course, weather and fueling "
            "are unverified",
            "Test race-specific pacing and transitions in training before relying on this preview",
        ],
        "saved": False,
    }
