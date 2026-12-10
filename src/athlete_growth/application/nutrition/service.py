"""Training-day and race-day nutrition planning."""

from __future__ import annotations

from athlete_growth.domain.nutrition import (
    FuelingContext,
    NutritionPlan,
    NutritionProfile,
)

NUTRITION_DISCLAIMER = (
    "General sports nutrition guidance only; individual medical or dietary needs require "
    "a qualified professional."
)


def carbohydrate_practice_range(
    duration_min: int, intensity: str = "moderate"
) -> tuple[int, int]:
    if duration_min <= 60:
        return (0, 0)
    if duration_min >= 150:
        return (30, 60) if intensity == "easy" else (60, 90)
    if duration_min >= 90:
        return (30, 60)
    return (0, 30)


class NutritionPlanner:
    def plan(self, profile: NutritionProfile, context: FuelingContext) -> NutritionPlan:
        carbs = carbohydrate_practice_range(context.duration_min, context.intensity)
        fluid = (
            (profile.rehearsed_fluid_ml_per_hour, profile.rehearsed_fluid_ml_per_hour)
            if profile.rehearsed_fluid_ml_per_hour is not None else None
        )
        sodium = (
            (profile.rehearsed_sodium_mg_per_hour, profile.rehearsed_sodium_mg_per_hour)
            if profile.rehearsed_sodium_mg_per_hour is not None else None
        )
        data_gaps: list[str] = []
        if profile.sweat_rate_ml_per_hour is None:
            data_gaps.append("personal sweat rate")
        else:
            data_gaps.append("sweat rate is a loss observation, not a fluid intake target")
        if fluid is None:
            data_gaps.append("rehearsed fluid intake; no individual ml/h target")
        if sodium is None:
            data_gaps.append("rehearsed sodium intake; no individual mg/h target")
        if context.temperature_c is None:
            data_gaps.append("temperature")
        elif context.temperature_c >= 28:
            data_gaps.append(
                "heat: fluid needs and tolerance require individual assessment; "
                "temperature alone does not justify a higher fixed intake"
            )
        if carbs[1] >= 60:
            data_gaps.append("high carbohydrate intake requires sport-specific gut practice")
        pre = (
            "Race day: use a rehearsed carbohydrate-rich meal 2–4 hours before start."
            if context.is_race
            else "Training day: use a familiar meal and arrive normally hydrated."
        )
        during = (
            "Use the carbohydrate range as a practice reference, not an untested race target. "
            "Drink according to thirst and known conditions; avoid overdrinking. "
            "Use only rehearsed fluid and sodium amounts when shown."
            if carbs[1] > 0
            else "No scheduled carbohydrate target for this short session; drink to thirst."
        )
        post = (
            f"Include carbohydrate and roughly {round(profile.weight_kg * 0.3)} g protein "
            "in a normal recovery meal."
        )
        return NutritionPlan(
            carbs,
            fluid,
            sodium,
            pre,
            during,
            post,
            profile.dietary_preferences,
            tuple(data_gaps),
            NUTRITION_DISCLAIMER,
        )
