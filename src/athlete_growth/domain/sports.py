"""Canonical sport names shared by planning, calibration and analysis."""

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


def normalize_sport(raw: object) -> str:
    if not isinstance(raw, str):
        return "other"
    return _ALIASES.get(raw.strip().lower().replace(" ", "_"), "other")
