"""Read-only, explicitly supplied context; never a persisted physiological threshold."""

from __future__ import annotations

import math
from typing import cast

_NUMBERS = {
    "target_pace_min_per_km": (1, 30),
    "target_pace_max_per_km": (1, 30),
    "target_hr_min_bpm": (20, 250),
    "target_hr_max_bpm": (20, 250),
    "main_start_sec": (0, 86400),
    "main_end_sec": (0, 86400),
    "target_duration_min": (0.01, 1440),
    "target_distance_m": (1, 1000000),
    "rpe": (0, 10),
    "pain": (0, 10),
}
_ENUMS = {
    "target_source": ("user_declared", "confirmed_plan", "recorded_test"),
    "talk_test": ("comfortable", "strained", "unknown"),
}


def validate_aerobic_context(value: object) -> dict[str, object]:
    if value is None:
        return {}
    if not isinstance(value, dict) or set(value) - (_NUMBERS.keys() | _ENUMS.keys()):
        raise ValueError("aerobic_context contains unsupported fields")
    result: dict[str, object] = {}
    for key, raw in value.items():
        if key in _NUMBERS:
            lower, upper = _NUMBERS[key]
            if (
                isinstance(raw, bool)
                or not isinstance(raw, (int, float))
                or not math.isfinite(raw)
                or not lower <= raw <= upper
            ):
                raise ValueError(f"aerobic_context.{key} is out of range")
            result[key] = float(raw)
        elif not isinstance(raw, str) or raw not in _ENUMS[key]:
            raise ValueError(f"aerobic_context.{key} is invalid")
        else:
            result[key] = raw
    if any(
        k in result
        for k in (
            "target_hr_min_bpm",
            "target_hr_max_bpm",
            "target_pace_min_per_km",
            "target_pace_max_per_km",
        )
    ):
        if "target_source" not in result:
            raise ValueError("intensity target requires its explicit target_source")
        if cast(float, result.get("target_hr_min_bpm", 20.0)) > cast(
            float, result.get("target_hr_max_bpm", 250.0)
        ):
            raise ValueError("heart-rate target bounds are reversed")
        if cast(float, result.get("target_pace_min_per_km", 1.0)) > cast(
            float, result.get("target_pace_max_per_km", 30.0)
        ):
            raise ValueError("pace target bounds are reversed")
    if ("main_start_sec" in result) != ("main_end_sec" in result):
        raise ValueError("main-set bounds must be supplied together")
    if "main_start_sec" in result and cast(float, result["main_start_sec"]) >= cast(
        float, result["main_end_sec"]
    ):
        raise ValueError("main-set bounds are reversed")
    return result


def aerobic_context_schema() -> dict[str, object]:
    return {
        "type": "object",
        "additionalProperties": False,
        "description": (
            "Read-only values explicitly supplied by this user or an existing confirmed plan/test. "
            "Never invent targets or treat this input as a saved LT1 calibration. "
            "Main boundaries use elapsed seconds from first FIT record; supply both or neither."
        ),
        "properties": {
            **{
                key: {"type": "number", "minimum": lo, "maximum": hi}
                for key, (lo, hi) in _NUMBERS.items()
            },
            **{key: {"type": "string", "enum": list(options)} for key, options in _ENUMS.items()},
        },
    }
