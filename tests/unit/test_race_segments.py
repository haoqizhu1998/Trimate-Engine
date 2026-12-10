from __future__ import annotations

import unittest
from datetime import date

from athlete_growth.application.race.segments import preview_race_segments


class RaceSegmentTests(unittest.TestCase):
    def test_triathlon_segments_use_correct_units_and_transitions(self) -> None:
        result = preview_race_segments(
            event_name="Synthetic Olympic",
            event_date=date(2026, 12, 1),
            sport="triathlon",
            segments=[
                {"sport": "swimming", "distance_km": 1.5, "target_duration_min": 30},
                {"sport": "transition", "target_duration_min": 3},
                {"sport": "cycling", "distance_km": 40, "target_duration_min": 80},
                {"sport": "transition", "target_duration_min": 2},
                {"sport": "running", "distance_km": 10, "target_duration_min": 50},
            ],
        )
        self.assertEqual(result["total_target_min"], 165)
        self.assertEqual(result["segments"][0]["derived_target"], {"pace_min_per_100m": 2})
        self.assertEqual(result["segments"][2]["derived_target"], {"speed_km_per_hour": 30})
        self.assertEqual(result["segments"][4]["derived_target"], {"pace_min_per_km": 5})
        self.assertEqual(result["segments"][4]["cumulative_target_min"], 165)
        self.assertIn("rehearse", " ".join(result["execution_considerations"]).lower())
        self.assertFalse(result["saved"])

    def test_triathlon_preview_checks_rehearsed_fueling_access_by_phase(self) -> None:
        result = preview_race_segments(
            event_name="Synthetic Olympic",
            event_date=date(2026, 12, 1),
            sport="triathlon",
            segments=[
                {"sport": "swimming", "distance_km": 1.5, "target_duration_min": 30},
                {"sport": "transition", "target_duration_min": 3},
                {"sport": "cycling", "distance_km": 40, "target_duration_min": 80},
                {"sport": "transition", "target_duration_min": 2},
                {"sport": "running", "distance_km": 10, "target_duration_min": 50},
            ],
            course_context={"temperature_c": 27, "wind_kph": 20,
                            "water_temperature_c": 19},
            fueling={
                "declared_tested_carbs_g_per_hour": 60,
                "carbs_per_serving_g": 30,
                "available_servings": 6,
                "opportunity_times_min": [20, 40, 70, 100, 120, 145],
            },
        )
        self.assertEqual(result["course_context"]["source"], "user supplied; unverified")
        self.assertEqual(result["fueling_review"]["excluded_swim_or_transition_opportunities_min"],
                         [20])
        self.assertEqual(result["fueling_review"]["accessible_servings"], 5)
        self.assertFalse(result["fueling_review"]["meets_declared_target"])
        self.assertTrue(result["segments"][2]["execution_focus"])
        self.assertIn("speed", " ".join(result["execution_considerations"]).lower())

    def test_invalid_course_or_fueling_context_is_rejected(self) -> None:
        base = dict(
            event_name="Synthetic Ride", event_date=date(2026, 12, 1),
            sport="cycling",
            segments=[{"sport": "cycling", "distance_km": 40,
                       "target_duration_min": 80}],
        )
        with self.assertRaisesRegex(ValueError, "course context"):
            preview_race_segments(**base, course_context={"wind_kph": -1})
        with self.assertRaisesRegex(ValueError, "fueling fields"):
            preview_race_segments(**base, fueling={"available_servings": 2})

    def test_mismatched_segments_are_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "do not match"):
            preview_race_segments(
                event_name="Synthetic",
                event_date=date(2026, 12, 1),
                sport="triathlon",
                segments=[
                    {"sport": "running", "distance_km": 10, "target_duration_min": 50}
                ],
            )


if __name__ == "__main__":
    unittest.main()
