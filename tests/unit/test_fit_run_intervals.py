from __future__ import annotations

import hashlib
import io
import unittest
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from athlete_growth.adapters.garmin_fit_context import extract_fit_context
from athlete_growth.adapters.stored_fit_context import StoredFitContextReader
from athlete_growth.domain.records import CanonicalRecord, EvidenceRef

START = datetime(2026, 10, 26, 7, tzinfo=UTC)


class Frame:
    def __init__(self, name: str, **values: object) -> None:
        self.name = name
        self.fields = [SimpleNamespace(name=key, value=value) for key, value in values.items()]


def record(seconds: float, distance: object = None, **values: object) -> Frame:
    return Frame("record", timestamp=START + timedelta(seconds=seconds),
                 distance=distance, **values)


def event(seconds: float, event_type: object, event_name: object = "timer") -> Frame:
    return Frame("event", timestamp=START + timedelta(seconds=seconds),
                 event=event_name, event_type=event_type)


def parse(frames: list[Frame]) -> dict[str, object]:
    class Reader:
        def __init__(self, _: object) -> None:
            pass

        def __enter__(self):
            return iter(frames)

        def __exit__(self, *_: object) -> None:
            pass

    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        archive.writestr("activity.fit", b"test-fixture")
    with patch("athlete_growth.adapters.garmin_fit_context.fitdecode.FitDataMessage", Frame), \
            patch("athlete_growth.adapters.garmin_fit_context.fitdecode.FitReader", Reader):
        return extract_fit_context(content.getvalue())


class FitRunIntervalsTests(unittest.TestCase):
    def test_record_pairs_keep_time_distance_and_endpoint_hr_without_private_coordinates(self):
        result = parse([
            record(0, 0, heart_rate=120, enhanced_altitude=100, temperature=20,
                   position_lat=123456, position_long=234567),
            record(10, 40, heart_rate=140, enhanced_altitude=102, temperature=22),
            record(30, 100, heart_rate=160, enhanced_altitude=99, temperature=24),
        ])
        intervals = result["analysis_intervals"]
        self.assertEqual(len(intervals), 2)
        self.assertEqual(intervals[0], {
            "start_sec": 0.0, "end_sec": 10.0, "distance_m": 40.0,
            "avg_hr": 130.0, "min_hr": 120.0, "max_hr": 140.0,
            "device_temperature_c": 21.0,
            "net_grade_percent_estimate": 5.0, "elevation_gain_m": 2.0,
            "elevation_loss_m": 0.0, "timer_active": True, "quality_flags": [],
        })
        self.assertEqual(intervals[1]["avg_hr"], 150)
        self.assertEqual(intervals[1]["elevation_loss_m"], 3)
        self.assertEqual(result["lap_intervals"], [])
        self.assertFalse(result["intervals_truncated"])
        self.assertNotIn("timestamp", str(intervals))
        self.assertNotIn("position", str(intervals))

    def test_missing_endpoint_values_are_not_interpolated_or_zero_filled(self):
        intervals = parse([
            record(0, 0, heart_rate=120, temperature=20, altitude=100),
            record(10, 30), record(20, 60, heart_rate=0, temperature=21),
        ])["analysis_intervals"]
        for interval in intervals:
            for key in ("avg_hr", "min_hr", "max_hr", "device_temperature_c", "elevation_gain_m",
                        "elevation_loss_m", "net_grade_percent_estimate"):
                self.assertNotIn(key, interval)
        self.assertIn("missing_heart_rate", intervals[0]["quality_flags"])

    def test_recorded_grade_precedes_altitude_estimate(self):
        interval = parse([
            record(0, 0, grade=1, altitude=100),
            record(10, 30, grade=3, altitude=109),
        ])["analysis_intervals"][0]
        self.assertEqual(interval["recorded_grade_percent"], 2)
        self.assertNotIn("net_grade_percent_estimate", interval)

    def test_long_gaps_and_nonincreasing_timestamps_stay_visible_and_flagged(self):
        intervals = parse([
            record(0, 0), record(31, 100), record(31, 110), record(20, 120),
        ])["analysis_intervals"]
        self.assertEqual(len(intervals), 3)
        self.assertIn("record_gap", intervals[0]["quality_flags"])
        self.assertIn("duplicate_timestamp", intervals[1]["quality_flags"])
        self.assertIn("backward_timestamp", intervals[2]["quality_flags"])
        self.assertEqual(intervals[2]["end_sec"], 20)

    def test_missing_invalid_and_negative_distance_are_distinguished(self):
        examples = [(None, "missing_distance"), (float("nan"), "invalid_distance"),
                    (-1, "invalid_distance"), (False, "invalid_distance"),
                    (90, "negative_distance_delta")]
        for value, flag in examples:
            with self.subTest(value=value):
                interval = parse([record(0, 100), record(10, value)])["analysis_intervals"][0]
                self.assertIn(flag, interval["quality_flags"])
                self.assertNotIn("distance_m", interval)

    def test_forward_sample_after_clock_reversal_cannot_double_count_elapsed_time(self):
        intervals = parse([
            record(0, 0), record(20, 60), record(10, 70), record(30, 100), record(40, 130),
        ])["analysis_intervals"]
        self.assertIn("backward_timestamp", intervals[1]["quality_flags"])
        self.assertIn("backward_timestamp", intervals[2]["quality_flags"])
        self.assertNotIn("backward_timestamp", intervals[3]["quality_flags"])

    def test_terminal_duplicate_is_disclosed_beyond_positive_duration_intervals(self):
        frames = [record(i, i * 3, heart_rate=140) for i in range(0, 3601, 10)]
        result = parse([*frames, record(3600, 10800, heart_rate=140)])
        self.assertIn("duplicate_timestamp", result["trace_quality_flags"])
        self.assertIn("duplicate_timestamp", result["analysis_intervals"][-1]["quality_flags"])

    def test_terminal_clock_reversal_is_disclosed_beyond_positive_duration_intervals(self):
        frames = [record(i, i * 3, heart_rate=140) for i in range(0, 3601, 10)]
        result = parse([*frames, record(3590, 10800, heart_rate=140)])
        self.assertIn("backward_timestamp", result["trace_quality_flags"])
        self.assertIn("backward_timestamp", result["analysis_intervals"][-1]["quality_flags"])

    def test_record_without_time_cannot_be_silently_bridged(self):
        intervals = parse([
            record(0, 0), Frame("record", distance=15), record(10, 30),
        ])["analysis_intervals"]
        self.assertIn("missing_timestamp", intervals[0]["quality_flags"])

    def test_timer_boundaries_apply_to_the_correct_record_pairs(self):
        intervals = parse([
            event(0, "start"), record(0, 0), record(10, 30),
            event(10, "stop_all"), record(20, 30), event(20, "start"),
            record(30, 60),
        ])["analysis_intervals"]
        self.assertEqual([item["timer_active"] for item in intervals], [True, False, True])
        self.assertIn("timer_paused", intervals[1]["quality_flags"])
        self.assertNotIn("timer_transition", intervals[0]["quality_flags"])

    def test_pause_between_record_samples_cannot_count_as_continuous_training(self):
        intervals = parse([
            event(0, "start"), record(0, 0), event(4, "stop"),
            event(8, "start"), record(10, 30),
        ])["analysis_intervals"]
        self.assertFalse(intervals[0]["timer_active"])
        self.assertIn("timer_transition", intervals[0]["quality_flags"])
        self.assertIn("timer_paused", intervals[0]["quality_flags"])

    def test_numeric_and_disable_timer_types_are_supported_other_events_ignored(self):
        for stop in (1, 4, 8, 9, "stop_disable", "stop_disable_all"):
            with self.subTest(stop=stop):
                intervals = parse([
                    event(0, 0, 0), record(0, 0), event(10, stop, 0),
                    record(10, 30), record(20, 30),
                ])["analysis_intervals"]
                self.assertEqual([i["timer_active"] for i in intervals], [True, False])
        interval = parse([
            record(0, 0), event(2, "stop", "course_point"), record(10, 30),
        ])["analysis_intervals"][0]
        self.assertTrue(interval["timer_active"])

    def test_laps_use_valid_relative_boundaries_and_preserve_one_based_index(self):
        result = parse([
            record(0, 0), record(10, 30), record(20, 60),
            Frame("lap", start_time=START, timestamp=START + timedelta(seconds=10)),
            Frame("lap", start_time=START + timedelta(seconds=10),
                  timestamp=START + timedelta(seconds=20)),
            Frame("lap", start_time=START + timedelta(seconds=20),
                  timestamp=START + timedelta(seconds=15)),
        ])
        self.assertEqual(result["lap_intervals"], [
            {"index": 1, "start_sec": 0.0, "end_sec": 10.0},
            {"index": 2, "start_sec": 10.0, "end_sec": 20.0},
        ])

    def test_explicit_laps_survive_sparse_record_coverage_with_shared_origin(self):
        result = parse([
            record(10, 30), record(20, 60),
            Frame("lap", start_time=START, timestamp=START + timedelta(seconds=30)),
        ])
        self.assertEqual(result["analysis_time_origin"], "first_record_timestamp")
        self.assertEqual(result["lap_intervals"], [
            {"index": 1, "start_sec": -10.0, "end_sec": 20.0},
        ])
        self.assertIn("lap_bounds_outside_record_coverage", result["trace_quality_flags"])

    def test_untimestamped_timer_invalidates_affected_pairs_and_surfaces_trace_quality(self):
        result = parse([
            event(0, "start"), record(0, 0), record(10, 30),
            Frame("event", event="timer", event_type="stop"),
            record(20, 60), event(20, "start"), record(30, 90), record(40, 120),
        ])
        intervals = result["analysis_intervals"]
        self.assertTrue(intervals[0]["timer_active"])
        self.assertFalse(intervals[1]["timer_active"])
        self.assertIn("timer_state_uncertain", intervals[1]["quality_flags"])
        self.assertTrue(intervals[-1]["timer_active"])
        self.assertIn("untimestamped_timer_event", result["trace_quality_flags"])

    def test_dangling_missing_time_and_late_untimestamped_timer_are_disclosed(self):
        result = parse([
            record(0, 0), record(10, 30), Frame("record", distance=45),
            Frame("event", event="timer", event_type="stop"),
        ])
        self.assertIn("missing_record_timestamp", result["trace_quality_flags"])
        self.assertIn("untimestamped_timer_event", result["trace_quality_flags"])

    def test_trace_bound_reports_truncation(self):
        with patch("athlete_growth.adapters.garmin_fit_context.MAX_TRACE_POINTS", 3,
                   create=True):
            result = parse([record(i, i * 3) for i in range(5)])
        self.assertEqual(len(result["analysis_intervals"]), 2)
        self.assertTrue(result["intervals_truncated"])
        self.assertEqual(result["recorded_sample_count"], 5)

    def test_interval_only_fit_is_available_and_reader_accepts_it(self):
        result = parse([record(0, 0), record(60, 180)])
        self.assertEqual(result["windows"], [])
        self.assertEqual(result["status"], "available")
        payload = b"cached-private-fixture"
        digest = hashlib.sha256(payload).hexdigest()
        activity = CanonicalRecord.create(
            athlete_id="a", kind="activity", occurred_at=START,
            data={"original_fit_zip_sha256": digest},
            evidence=(EvidenceRef("garmin-cn", "test", START),),
        )
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "garmin-cn" / "assets" / digest[:2] / f"{digest}.zip"
            path.parent.mkdir(parents=True)
            path.write_bytes(payload)
            with patch("athlete_growth.adapters.stored_fit_context.extract_fit_context",
                       return_value=result):
                context = StoredFitContextReader(root).read(activity)
        self.assertEqual(context["source"], "garmin-cn")
        self.assertEqual(context["analysis_intervals"], result["analysis_intervals"])


if __name__ == "__main__":
    unittest.main()
