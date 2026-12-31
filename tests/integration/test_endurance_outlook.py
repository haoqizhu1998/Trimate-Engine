"""Synthetic current records only, no device connection or personal vault."""
from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from athlete_growth.adapters.storage import SQLiteRecordStore
from athlete_growth.application.performance import EndurancePerformanceService
from athlete_growth.domain.records import CanonicalRecord, EvidenceRef

NOW = datetime(2026, 3, 2, 12, tzinfo=UTC)


class EnduranceTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.store = SQLiteRecordStore(Path(folder) / "test.sqlite3")
        self.service = EndurancePerformanceService("demo", self.store, now=NOW)

    def add(self, ago, *, source="a", owner="demo", kind="activity", flags=(), **data):
        at = NOW - timedelta(days=ago)
        row = CanonicalRecord.create(
            athlete_id=owner, kind=kind, occurred_at=at, data=data, quality_flags=flags,
            evidence=(EvidenceRef(source, str(ago), at),),
        )
        self.store.save(row)
        return row.record_id

    def test_switch_keeps_independent_load_separate_and_counts_coverage(self):
        for age in (1, 2, 8, 15, 22):
            self.add(age, source="b" if age == 1 else "a", sport="running",
                     distance_m=10000, duration_min=50, rpe=4, training_load=42)
        self.add(1.5, owner="foreign", sport="running", duration_min=999, rpe=9)
        self.add(-1, sport="running", duration_min=999, rpe=9)
        row = self.service.get_training_load_context(sport="running")["sports"][0]
        self.assertIn("independent_load", row)
        self.assertEqual(row["load_7d"], 42)
        self.assertFalse(row["load_7d_complete"])
        self.assertEqual(row["load_7d_sessions"], 1)
        self.assertIsNone(row["load_ratio"])
        load = row["independent_load"]
        self.assertEqual(load["total_7d"], 400)
        self.assertEqual(load["previous_3_week_mean"], 200)
        self.assertEqual(load["change_percent"], 100)
        self.assertEqual(load["method"], "session_rpe")

    def test_partial_coverage_is_unknown_not_zero(self):
        self.add(1, sport="running", duration_min=60, training_load=50, rpe=5)
        self.add(2, sport="running", duration_min=50)
        self.add(3, sport="running", duration_min=55, rpe=True)
        self.add(4, sport="running", duration_min=55, rpe=8, flags=("bad",))
        load = self.service.get_training_load_context()
        self.assertIn("independent_load", load)
        observed = load["independent_load"]
        self.assertEqual(observed["known_7d"], 300)
        self.assertEqual((observed["covered_7d"], observed["sessions_7d"]), (1, 4))
        self.assertIsNone(observed["total_7d"])
        self.assertIsNone(observed["change_percent"])
        empty = self.service.get_training_load_context(sport="cycling")["independent_load"]
        self.assertIsNone(empty["total_7d"])

    def test_confirmed_rpe_links_once_and_combines_sports(self):
        rid = self.add(1, sport="running", duration_min=60, training_load=200)
        self.add(0.5, kind="plan-execution:p:s", activity_id=rid, rpe=4, status="completed")
        self.add(2, sport="cycling", duration_min=30, rpe=2, avg_power_w=180)
        data = self.service.get_training_load_context()
        self.assertIn("independent_load", data)
        self.assertEqual(data["independent_load"]["total_7d"], 300)
        self.assertEqual(data["sports"][0]["independent_load"]["total_7d"], 240)
        self.add(0.25, kind="plan-execution:q:r", activity_id=rid, rpe=8, status="partial")
        self.assertIsNone(self.service.get_training_load_context()["independent_load"]["total_7d"])

    def test_performance_pairs_like_sessions_without_inventing_a_threshold(self):
        for age, minutes in [(40, 50), (32, 50), (19, 48), (5, 48)]:
            self.add(age, sport="running", duration_min=minutes, distance_m=10000,
                     avg_hr=140, rpe=4, avg_temperature_c=16, elevation_gain_m=20)
        self.add(3, sport="running", duration_min=35, distance_m=10000, avg_hr=176, rpe=9)
        row = self.service.get_sport_progress_context(sport="running")["sports"][0]
        self.assertIn("matched_performance", row)
        result = row["matched_performance"]
        self.assertEqual(result["pair_count"], 2)
        self.assertEqual(result["metric"], "speed_mps")
        self.assertEqual(result["median_change_percent"], 4.17)
        self.assertEqual(result["direction"], "higher_output")
        self.assertEqual(row["fitness_trend"], "not_determined")

    def test_uncertain_pairing_does_not_issue_a_trend(self):
        for age, temp in [(39, 17), (32, 17), (18, 32), (8, 18)]:
            self.add(age, sport="cycling", duration_min=60, avg_hr=142, avg_power_w=180,
                     rpe=4, avg_temperature_c=temp)
        row = self.service.get_sport_progress_context(sport="cycling")["sports"][0]
        self.assertIn("matched_performance", row)
        self.assertEqual(row["matched_performance"]["pair_count"], 1)
        self.assertEqual(row["matched_performance"]["direction"], "insufficient")
        self.assertIsNone(row["matched_performance"]["median_change_percent"])

    def test_cycling_power_and_swimming_speed_use_distinct_repeatable_sessions(self):
        for age in (41, 32, 20, 6):
            self.add(age, sport="cycling", duration_min=60, indoor=True,
                     rpe=4, avg_power_w=200 if age >= 21 else 210)
            self.add(age, sport="lap_swimming", pool_length_m=25, distance_m=2000,
                     duration_min=40 if age >= 21 else 38, avg_hr=142)
        progress = self.service.get_sport_progress_context()
        self.assertEqual(progress["window"], {"start": "2026-01-20", "end": "2026-03-02"})
        cycling, swimming = (row["matched_performance"] for row in progress["sports"])
        for result in (cycling, swimming):
            self.assertEqual(result["direction"], "higher_output")
            self.assertEqual(result["confidence"], "moderate")
            self.assertEqual(result["pair_count"], 2)
            self.assertEqual(len({rid for pair in result["evidence_pairs"] for rid in pair}), 4)
            self.assertEqual(result["before"]["end"], "2026-02-09")
            self.assertEqual(result["after"]["start"], "2026-02-10")
        self.assertEqual(cycling["metric"], "avg_power_w")
        self.assertEqual(cycling["median_change_percent"], 5.0)
        self.assertEqual(swimming["metric"], "speed_mps")
        self.assertEqual(swimming["median_change_percent"], 5.26)

    def test_source_switch_and_uncontrolled_conditions_do_not_quantify_a_gain(self):
        for age in (41, 32, 20, 6):
            self.add(age, source="garmin-cn" if age >= 21 else "coros",
                     sport="running", duration_min=45 if age >= 21 else 43,
                     distance_m=8000, rpe=3, avg_temperature_c=15, elevation_gain_m=20)
            self.add(age, sport="swimming", distance_m=2000, rpe=4, duration_min=40)
            self.add(age, sport="cycling", duration_min=60, avg_hr=142, indoor=True,
                     avg_power_w=175, rpe=4 if age >= 21 else 7)
        results = [
            row["matched_performance"]
            for row in self.service.get_sport_progress_context()["sports"]
        ]
        self.assertEqual(results[0]["direction"], "verify_source")
        self.assertEqual(results[1]["pair_count"], 0)
        self.assertEqual(results[2]["confidence"], "low")
        for result in results:
            self.assertIsNone(result["median_change_percent"])

    def test_excludes_different_terrain_pool_length_and_future_sessions(self):
        for age in (42, 40, 30, 20, 2, -0.05):
            self.add(age, sport="running", distance_m=5000, rpe=4, duration_min=24,
                     elevation_gain_m=20 if age >= 21 else 95, avg_temperature_c=19)
            self.add(age, sport="lap_swimming", distance_m=1500, avg_hr=140, duration_min=31,
                     pool_length_m=50 if age >= 21 else 25)
        for row in self.service.get_sport_progress_context()["sports"]:
            match = row["matched_performance"]
            self.assertEqual(match["before"]["usable_sessions"], 2)
            self.assertEqual(match["after"]["usable_sessions"], 2)
            self.assertEqual(match["pair_count"], 0)
            self.assertIsNone(match["median_change_percent"])

    def test_invalid_scale_qualitative_feedback_and_future_execution_are_not_rpe(self):
        first = self.add(2, sport="running", duration_min=45, distance_m=8000,
                         rpe=9, rpe_scale="6-20")
        self.add(1, sport="running", duration_min=35, effort="hard", distance_m=6000)
        self.add(-0.1, kind="plan-execution:p:s", activity_id=first, status="completed", rpe=5)
        self.add(0.2, kind="plan-execution:p:t", activity_id=first, status="skipped", rpe=5)
        self.add(0.1, owner="other", kind="plan-execution:p:u", activity_id=first,
                 status="completed", rpe=7)
        row = self.service.get_training_load_context()["sports"][0]
        self.assertEqual(row["independent_load"]["covered_7d"], 0)
        self.assertIsNone(row["independent_load"]["known_7d"])
        self.assertIsNone(row["load_7d"])
        self.assertEqual(row["external_volume"]["duration_min"]["total_7d"], 80)
        self.assertEqual(row["external_volume"]["distance_m"]["total_7d"], 14000)
