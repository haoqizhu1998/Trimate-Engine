from __future__ import annotations

import hashlib
import io
import unittest
import zipfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from athlete_growth.adapters.garmin_fit_context import extract_fit_context
from athlete_growth.adapters.stored_fit_context import StoredFitContextReader
from athlete_growth.application.performance import EndurancePerformanceService
from athlete_growth.domain.records import CanonicalRecord, EvidenceRef


class MemoryRecords:
    def __init__(self, records: list[CanonicalRecord]) -> None:
        self.records = records

    def list_current(self, athlete_id: str, *, kind: str | None = None):
        return [
            item
            for item in self.records
            if item.athlete_id == athlete_id and (kind is None or item.kind == kind)
        ]


def activity(sport: str, distance_m: float, duration_min: float, *, athlete: str = "a"):
    return CanonicalRecord.create(
        athlete_id=athlete,
        kind="activity",
        occurred_at=datetime(2026, 10, 26, tzinfo=UTC),
        data={
            "sport": sport,
            "distance_m": distance_m,
            "duration_min": duration_min,
            "laps": [{"distance_m": distance_m / 2, "duration_min": duration_min / 2}],
        },
    )


class EndurancePerformanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.running = activity("running", 10000, 50)
        self.cycling = activity("cycling", 40000, 60)
        self.swimming = activity("swimming", 1500, 30)
        self.triathlon = activity("triathlon", 51500, 180)
        self.foreign = activity("running", 5000, 25, athlete="b")
        self.service = EndurancePerformanceService(
            "a",
            MemoryRecords(
                [self.running, self.cycling, self.swimming, self.triathlon, self.foreign]
            ),
            now=datetime(2026, 10, 27, tzinfo=UTC),
        )

    def test_sport_units_and_triathlon_guard(self) -> None:
        self.assertEqual(
            self.service.analyze_session(self.running.record_id)["summary"],
            {"pace_min_per_km": 5.0},
        )
        self.assertEqual(
            self.service.analyze_session(self.cycling.record_id)["summary"],
            {"speed_km_per_hour": 40.0},
        )
        self.assertEqual(
            self.service.analyze_session(self.swimming.record_id)["summary"],
            {"pace_min_per_100m": 2.0},
        )
        triathlon = self.service.analyze_session(self.triathlon.record_id)
        self.assertEqual(triathlon["summary"], {})
        self.assertIn("segment disciplines", " ".join(triathlon["data_gaps"]))

    def test_analysis_sections_separate_observation_and_interpretation(self) -> None:
        result = self.service.analyze_session(self.running.record_id)
        sections = result["analysis_sections"]
        self.assertEqual(sections["external_output"]["metrics"]["pace_min_per_km"], 5.0)
        self.assertEqual(sections["internal_response"]["status"], "insufficient")
        self.assertEqual(sections["training_intent"]["status"], "not_recorded")
        self.assertEqual(sections["within_session_pattern"]["status"], "insufficient")
        self.assertEqual(sections["history_reference"]["status"], "insufficient")
        self.assertEqual(sections["evidence_quality"]["detail_status"], "summary_only")
        self.assertNotIn("training effect", str(sections["external_output"]))

    def test_structured_report_has_ordered_evidence_and_no_invented_advanced_metrics(self) -> None:
        report = self.service.analyze_session(self.running.record_id)["structured_report"]
        self.assertEqual(report["schema_version"], "3.0")
        self.assertEqual(report["section_order"], [
            "training_summary", "body_state", "current_training_goal",
            "detailed_data_analysis", "cause_analysis", "future_recommendations",
        ])
        self.assertEqual(list(report["sections"]), report["section_order"])
        self.assertEqual(report["sport_module"]["variant"], "running")
        self.assertEqual(
            report["sport_module"]["calculated_metrics"], {"pace_min_per_km": 5.0}
        )
        self.assertNotIn("GAP", report["sport_module"]["observed_metrics"])
        self.assertIn("GAP", report["sport_module"]["not_yet_analyzed_by_product"])
        self.assertEqual(
            report["sections"]["current_training_goal"]["plan_completion"],
            "not_assessed",
        )
        segments = report["sections"]["detailed_data_analysis"]["segments"]
        self.assertEqual(segments["row_source"], "lap_splits")
        self.assertFalse(segments["fixed_distance_splits_computed"])
        self.assertFalse(report["evidence_and_gaps"]["sample_series_analyzed"])
        self.assertIn("do not claim a cause", report["sections"]["cause_analysis"]["rule"])

    def test_auto_identifies_intervals_and_judges_work_without_plan(self) -> None:
        speeds = [4.0, 2.0, 3.9, 2.0, 3.5, 2.0, 3.4]
        laps = [{"duration_min": 3, "distance_m": speed * 180,
                 "avg_hr": 130 + index * 4}
                for index, speed in enumerate(speeds)]
        record = CanonicalRecord.create(
            athlete_id="a", kind="activity",
            occurred_at=datetime(2026, 10, 26, tzinfo=UTC),
            data={"sport": "running", "duration_min": 21,
                  "distance_m": sum(row["distance_m"] for row in laps),
                  "laps": laps},
        )
        result = EndurancePerformanceService(
            "a", MemoryRecords([record])
        ).analyze_session(record.record_id)
        card = result["type_specific_execution"]
        self.assertEqual(card["type"], "interval")
        self.assertEqual(card["source"], "automatically_inferred_structure")
        self.assertEqual(card["work_bout_count"], 4)
        self.assertEqual(card["recovery_bout_count"], 3)
        self.assertEqual(card["judgement"], "lower_late")
        self.assertEqual(card["goal_attainment"], "not_assessed_without_explicit_target")
        self.assertEqual(result["structured_report"]["sections"]["training_summary"]
                         ["execution_judgement"], "lower_late")

    def test_hilly_speed_changes_do_not_claim_intervals(self) -> None:
        laps = [
            {"duration_min": 3, "distance_m": speed * 180,
             "elevation_gain_m": gain, "elevation_loss_m": loss}
            for speed, gain, loss in (
                (4, 0, 25), (2, 30, 0), (4, 0, 25), (2, 30, 0),
                (4, 0, 25), (2, 30, 0), (4, 0, 25)
            )
        ]
        record = CanonicalRecord.create(
            athlete_id="a", kind="activity",
            occurred_at=datetime(2026, 10, 26, tzinfo=UTC),
            data={"sport": "running", "duration_min": 21,
                  "distance_m": sum(row["distance_m"] for row in laps),
                  "laps": laps},
        )
        card = EndurancePerformanceService(
            "a", MemoryRecords([record])
        ).analyze_session(record.record_id)["type_specific_execution"]
        self.assertEqual(card["type"], "continuous_or_variable")
        self.assertIn("terrain differences", " ".join(card["limitations"]))

    def test_long_type_requires_own_prior_history(self) -> None:
        current = activity("running", 18000, 100)
        prior = []
        for days, minutes in ((1, 45), (2, 50), (3, 55)):
            item = CanonicalRecord.create(
                athlete_id="a", kind="activity",
                occurred_at=current.occurred_at - timedelta(days=days),
                data={"sport": "running", "duration_min": minutes,
                      "distance_m": minutes * 180},
            )
            prior.append(item)
        card = EndurancePerformanceService(
            "a", MemoryRecords([current, *prior])
        ).analyze_session(current.record_id)["type_specific_execution"]
        self.assertEqual(card["type"], "long_relative_to_history")
        self.assertEqual(card["prior_same_sport_median_duration_min"], 50)

    def test_internal_fit_windows_use_full_series_but_public_context_is_bounded(self) -> None:
        content = b"verified-cached-fit-zip-placeholder"
        digest = hashlib.sha256(content).hexdigest()
        start = datetime(2026, 10, 26, tzinfo=UTC)
        record = CanonicalRecord.create(
            athlete_id="a", kind="activity", occurred_at=start,
            data={"sport": "running", "duration_min": 20,
                  "distance_m": 3600, "original_fit_zip_sha256": digest},
            evidence=(EvidenceRef("garmin-cn", "example", start),),
        )
        windows = [{
            "offset_min": index, "elapsed_seconds": 40,
            "speed_mps_from_elapsed": 4.0 if index % 2 == 0 else 2.0,
            "recorded_grade_percent_median": 0.0,
            "heart_rate_bpm_median": 140 + index,
            "device_temperature_c_median": 21.0,
        } for index in range(20)]
        with TemporaryDirectory() as directory:
            raw = Path(directory)
            asset = raw / "garmin-cn" / "assets" / digest[:2] / f"{digest}.zip"
            asset.parent.mkdir(parents=True)
            asset.write_bytes(content)
            with patch(
                "athlete_growth.adapters.stored_fit_context.extract_fit_context",
                return_value={"windows": windows, "window_minutes": 1,
                              "recorded_sample_count": 120,
                              "windows_truncated": False},
            ):
                result = EndurancePerformanceService(
                    "a", MemoryRecords([record]), context_reader=StoredFitContextReader(raw)
                ).analyze_session(record.record_id)
        card = result["type_specific_execution"]
        self.assertEqual(card["type"], "interval")
        self.assertEqual(card["work_bout_count"], 10)
        self.assertEqual(card["segment_source"], "fit_minute_windows")
        self.assertEqual(result["environment_context"]["time_window_count"], 20)
        self.assertLessEqual(len(result["environment_context"]["time_windows"]), 12)
        self.assertNotIn("_analysis_windows", str(result))

    def test_report_variant_requires_explicit_sport_and_pool_length(self) -> None:
        examples = [
            ("indoor_cycling", "indoor_cycling", None),
            ("cycling", "cycling", None),
            ("lap_swimming", "pool_swimming", 25),
            ("swimming", "swimming", None),
            ("open_water_swimming", "open_water_swimming", None),
            ("triathlon", "triathlon", None),
            ("brick_workout", "brick", None),
        ]
        for source_sport, expected, pool_length in examples:
            with self.subTest(source_sport=source_sport):
                data = {"sport": source_sport, "duration_min": 50, "distance_m": 1000}
                if pool_length is not None:
                    data["pool_length_m"] = pool_length
                record = CanonicalRecord.create(
                    athlete_id="a", kind="activity",
                    occurred_at=datetime(2026, 10, 26, tzinfo=UTC), data=data,
                )
                report = EndurancePerformanceService(
                    "a", MemoryRecords([record])
                ).analyze_session(record.record_id)["structured_report"]
                self.assertEqual(report["sport_module"]["variant"], expected)
                self.assertEqual(
                    report["sport_module"]["observed_metrics"].get("pool_length_m"),
                    pool_length,
                )
                if expected in {"triathlon", "brick"}:
                    self.assertEqual(report["sport_module"]["calculated_metrics"], {})

    def test_recorded_and_calculated_speed_difference_is_flagged_as_time_basis(self) -> None:
        record = CanonicalRecord.create(
            athlete_id="a", kind="activity",
            occurred_at=datetime(2026, 10, 26, tzinfo=UTC),
            data={"sport": "running", "duration_min": 50, "distance_m": 10000,
                  "avg_speed_mps": 4.0},
        )
        external = EndurancePerformanceService(
            "a", MemoryRecords([record])
        ).analyze_session(record.record_id)["analysis_sections"]["external_output"]
        self.assertEqual(external["speed_cross_check"]["status"], "different")
        self.assertIn("time bases", external["speed_cross_check"]["interpretation"])

    def test_cached_fit_environment_is_time_aligned_and_read_without_resync(self) -> None:
        class FakeFrame:
            name = "record"

            def __init__(self, values: dict[str, object]) -> None:
                self.fields = [SimpleNamespace(name=key, value=value)
                               for key, value in values.items()]

        class FakeReader:
            def __init__(self, _: io.BytesIO) -> None:
                pass

            def __enter__(self):
                return iter(frames)

            def __exit__(self, *_: object) -> None:
                return None

        start = datetime(2026, 10, 26, 7, tzinfo=UTC)
        frames = [FakeFrame({
            "timestamp": start + timedelta(seconds=seconds),
            "distance": distance,
            "enhanced_altitude": altitude,
            "temperature": temperature,
            "heart_rate": hr,
        }) for seconds, distance, altitude, temperature, hr in (
            (0, 0, 100, 20, 130), (30, 100, 106, 21, 145),
            (60, 110, 107, 22, 150), (90, 220, 100, 23, 155),
        )]
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("activity.fit", b"fake-fit")
        content = stream.getvalue()
        digest = hashlib.sha256(content).hexdigest()
        with patch(
            "athlete_growth.adapters.garmin_fit_context.fitdecode.FitDataMessage", FakeFrame
        ), patch(
            "athlete_growth.adapters.garmin_fit_context.fitdecode.FitReader", FakeReader
        ):
            parsed = extract_fit_context(content)
            self.assertEqual(parsed["status"], "available")
            self.assertEqual(parsed["windows"][0]["net_grade_percent_estimate"], 6.0)
            self.assertEqual(parsed["windows"][0]["device_temperature_c_median"], 20.5)
            self.assertEqual(parsed["windows"][0]["speed_mps_from_elapsed"], 3.333)
            self.assertEqual(parsed["windows"][1]["net_grade_percent_estimate"], -6.36)
            with TemporaryDirectory() as directory:
                raw = Path(directory)
                artifact = raw / "garmin-cn" / "assets" / digest[:2] / f"{digest}.zip"
                artifact.parent.mkdir(parents=True)
                artifact.write_bytes(content)
                record = CanonicalRecord.create(
                    athlete_id="a", kind="activity", occurred_at=start,
                    data={"sport": "running", "duration_min": 10,
                          "distance_m": 2000, "original_fit_zip_sha256": digest},
                    evidence=(EvidenceRef("garmin-cn", "123", start),),
                )
                result = EndurancePerformanceService(
                    "a", MemoryRecords([record]), context_reader=StoredFitContextReader(raw)
                ).analyze_session(record.record_id)
                environment = result["environment_context"]
                self.assertEqual(environment["status"], "fit_time_windows")
                self.assertEqual(environment["time_window_count"], 2)
                self.assertEqual(
                    result["structured_report"]["sections"]["detailed_data_analysis"]
                    ["environment_context"]["time_windows"][0]["heart_rate_bpm_median"],
                    137.5,
                )
                artifact.write_bytes(b"tampered")
                unavailable = EndurancePerformanceService(
                    "a", MemoryRecords([record]), context_reader=StoredFitContextReader(raw)
                ).get_activity_detail(record.record_id)["environment_context"]
                self.assertEqual(unavailable["status"], "unavailable")

    def test_lap_environment_preserves_below_zero_temperature(self) -> None:
        record = CanonicalRecord.create(
            athlete_id="a", kind="activity",
            occurred_at=datetime(2026, 10, 26, tzinfo=UTC),
            data={"sport": "running", "distance_m": 1000, "duration_min": 5,
                  "avg_temperature_c": -3,
                  "laps": [{"distance_m": 1000, "duration_min": 5,
                            "elevation_gain_m": 30, "avg_temperature_c": -4}]},
        )
        result = EndurancePerformanceService("a", MemoryRecords([record])).analyze_session(
            record.record_id
        )
        self.assertEqual(result["metrics"]["avg_temperature_c"], -3)
        self.assertEqual(result["lap_splits"][0]["avg_temperature_c"], -4)
        self.assertEqual(result["environment_context"]["status"], "lap_summary_only")

    def test_every_recorded_lap_is_reachable_with_descriptive_page_review(self) -> None:
        laps = [
            {"distance_m": 1000, "duration_min": 5 + index / 100,
             "avg_hr": 140 + index / 10, "avg_temperature_c": -2,
             "secret_route": "must not leak"}
            for index in range(205)
        ]
        record = CanonicalRecord.create(
            athlete_id="a", kind="activity",
            occurred_at=datetime(2026, 10, 26, tzinfo=UTC),
            data={"sport": "running", "duration_min": 1200,
                  "distance_m": 205000, "laps": laps},
        )
        service = EndurancePerformanceService("a", MemoryRecords([record]))
        analysis = service.analyze_session(record.record_id)
        self.assertEqual(len(analysis["lap_splits"]), 200)
        self.assertEqual(analysis["segment_paging"]["total_recorded_laps"], 205)
        seen = []
        offset = 0
        while True:
            page = service.get_activity_segment_page(record.record_id, offset=offset, limit=100)
            seen.extend(page["segments"])
            if not page["has_more"]:
                break
            offset = page["next_offset"]
        self.assertEqual([row["index"] for row in seen], list(range(1, 206)))
        self.assertEqual(seen[100]["comparison_to_previous"]["status"],
                         "descriptive_adjacent_change")
        self.assertEqual(seen[-1]["avg_temperature_c"], -2)
        self.assertNotIn("secret_route", str(seen))

        old = CanonicalRecord.create(
            athlete_id="a", kind="activity",
            occurred_at=datetime(2026, 10, 26, tzinfo=UTC),
            data={"sport": "running", "lap_count": 205, "laps": laps[:200]},
        )
        old_analysis = EndurancePerformanceService(
            "a", MemoryRecords([old])
        ).analyze_session(old.record_id)
        self.assertFalse(old_analysis["segment_paging"]["all_recorded_laps_accessible"])
        self.assertIn("re-sync", " ".join(old_analysis["data_gaps"]))

    def test_segment_page_keeps_malformed_row_and_refuses_unlike_comparison(self) -> None:
        record = CanonicalRecord.create(
            athlete_id="a", kind="activity",
            occurred_at=datetime(2026, 10, 26, tzinfo=UTC),
            data={"sport": "cycling", "laps": [
                {"distance_m": 5000, "duration_min": 10, "avg_power_w": 180},
                "bad source lap",
                {"distance_m": 1000, "duration_min": 2, "avg_power_w": 300},
            ]},
        )
        service = EndurancePerformanceService("a", MemoryRecords([record]))
        page = service.get_activity_segment_page(record.record_id)
        self.assertEqual([row["index"] for row in page["segments"]], [1, 2, 3])
        self.assertIn("malformed", page["segments"][1]["data_gaps"][0])
        self.assertEqual(page["segments"][2]["comparison_to_previous"]["status"],
                         "not_comparable")
        with self.assertRaisesRegex(ValueError, "current activity record not found"):
            self.service.get_activity_segment_page(self.foreign.record_id)

    def test_legacy_coros_lap_fields_remain_readable_without_reimport(self) -> None:
        record = CanonicalRecord.create(
            athlete_id="a", kind="activity",
            occurred_at=datetime(2026, 10, 26, tzinfo=UTC),
            data={"sport": "running", "laps": [
                {"durationSeconds": 300, "distanceMeters": 1000, "avgHr": 145},
                {"durationSeconds": 310, "distanceMeters": 1000, "avgHr": 149},
            ]},
        )
        service = EndurancePerformanceService("a", MemoryRecords([record]))
        page = service.get_activity_segment_page(record.record_id)
        self.assertEqual(page["segments"][0]["pace_min_per_km"], 5.0)
        self.assertEqual(page["segments"][1]["comparison_to_previous"]["heart_rate_delta_bpm"], 4)
        self.assertEqual(len(service.analyze_session(record.record_id)["lap_splits"]), 2)

    def test_athlete_ownership_and_insufficient_baseline(self) -> None:
        with self.assertRaisesRegex(ValueError, "current activity record not found"):
            self.service.analyze_session(self.foreign.record_id)
        baseline = self.service.get_sport_baseline("running")
        self.assertEqual(baseline["sample_count"], 1)
        self.assertEqual(baseline["status"], "insufficient")
        self.assertNotIn(self.foreign.record_id, baseline["evidence_ids"])

    def test_training_load_context_is_sport_scoped_and_descriptive(self) -> None:
        context = self.service.get_training_load_context(sport="running")
        self.assertEqual(len(context["sports"]), 1)
        self.assertEqual(context["sports"][0]["sessions_7d"], 1)
        self.assertIsNone(context["sports"][0]["load_ratio"])
        self.assertNotIn(self.foreign.record_id, str(context))

    def test_six_week_progress_is_exposure_only_and_athlete_scoped(self) -> None:
        end = date(2026, 10, 27)
        start = end - timedelta(days=41)
        records = [
            CanonicalRecord.create(
                athlete_id="a", kind="activity",
                occurred_at=datetime.combine(
                    start + timedelta(days=index * 7), datetime.min.time(), tzinfo=UTC
                ),
                data={"sport": "running", "duration_min": 60 if index < 3 else 90,
                      "distance_m": 10000},
            ) for index in range(6)
        ]
        foreign = CanonicalRecord.create(
            athlete_id="b", kind="activity",
            occurred_at=datetime(2026, 10, 26, tzinfo=UTC),
            data={"sport": "running", "duration_min": 9000},
        )
        service = EndurancePerformanceService(
            "a", MemoryRecords([*records, foreign]),
            now=datetime(2026, 10, 27, tzinfo=UTC),
        )
        context = service.get_sport_progress_context(sport="running")
        row = context["sports"][0]
        self.assertEqual(row["duration_change_percent"], 50.0)
        self.assertEqual([week["sessions"] for week in row["weeks"]], [1] * 6)
        self.assertEqual(row["fitness_trend"], "not_determined")
        self.assertNotIn(foreign.record_id, str(context))
        with self.assertRaisesRegex(ValueError, "future"):
            service.get_sport_progress_context(end_date=date(2026, 10, 28))

    def test_six_week_progress_marks_quality_gap_and_uses_profile_day(self) -> None:
        flagged = CanonicalRecord.create(
            athlete_id="a", kind="activity",
            occurred_at=datetime(2026, 10, 26, 16, 30, tzinfo=UTC),
            data={"sport": "cycling", "duration_min": 45},
            quality_flags=("suspect_duration",),
        )
        service = EndurancePerformanceService(
            "a", MemoryRecords([flagged]), timezone_name="Asia/Shanghai",
            now=datetime(2026, 10, 27, 1, tzinfo=UTC),
        )
        row = service.get_sport_progress_context(sport="cycling")["sports"][0]
        self.assertEqual(row["weeks"][-1]["sessions"], 1)
        self.assertEqual(row["weeks"][-1]["duration_coverage"], 0)
        self.assertIsNone(row["duration_change_percent"])
        self.assertIn("quality flags", " ".join(row["data_gaps"]))

    def test_similar_sessions_use_only_prior_comparable_quality_checked_history(self) -> None:
        current = CanonicalRecord.create(
            athlete_id="a", kind="activity",
            occurred_at=datetime(2026, 10, 26, tzinfo=UTC),
            data={"sport": "running", "duration_min": 50, "distance_m": 10000},
        )
        peers = [
            CanonicalRecord.create(
                athlete_id="a", kind="activity",
                occurred_at=current.occurred_at - timedelta(days=offset),
                data={"sport": "running", "duration_min": minutes, "distance_m": 10000},
            )
            for offset, minutes in ((7, 49), (14, 50), (21, 51))
        ]
        excluded = CanonicalRecord.create(
            athlete_id="a", kind="activity",
            occurred_at=current.occurred_at - timedelta(days=3),
            data={"sport": "running", "duration_min": 90, "distance_m": 10000},
        )
        future = CanonicalRecord.create(
            athlete_id="a", kind="activity",
            occurred_at=current.occurred_at + timedelta(days=1),
            data={"sport": "running", "duration_min": 40, "distance_m": 10000},
        )
        result = EndurancePerformanceService(
            "a", MemoryRecords([current, *peers, excluded, future]),
            now=datetime(2026, 10, 27, tzinfo=UTC),
        ).analyze_session(current.record_id)["similar_sessions"]
        self.assertEqual(result["status"], "descriptive")
        self.assertEqual(result["sample_count"], 3)
        self.assertEqual(result["median"], 5.0)
        self.assertEqual(result["current"], 5.0)
        self.assertEqual(result["difference_percent"], 0.0)
        self.assertNotIn(excluded.record_id, result["evidence_ids"])
        self.assertNotIn(future.record_id, result["evidence_ids"])
        self.assertIn("not controlled", " ".join(result["limitations"]))

    def test_similar_sessions_exclude_other_sources_and_session_types(self) -> None:
        when = datetime(2026, 10, 26, tzinfo=UTC)

        def logged(offset: int, source: str, session_type: str | None):
            data = {"sport": "running", "duration_min": 50, "distance_m": 10000}
            if session_type is not None:
                data["session_type"] = session_type
            return CanonicalRecord.create(
                athlete_id="a", kind="activity", occurred_at=when - timedelta(days=offset),
                data=data,
                evidence=(EvidenceRef(source, f"{source}-{offset}", when),),
            )

        current = logged(0, "garmin-cn", "aerobic")
        same_source = [logged(day, "garmin-cn", "aerobic") for day in (7, 14, 21)]
        wrong_source = logged(4, "file-import", "aerobic")
        wrong_type = logged(5, "garmin-cn", "interval")
        result = EndurancePerformanceService(
            "a", MemoryRecords([current, *same_source, wrong_source, wrong_type]),
        ).analyze_session(current.record_id)["similar_sessions"]
        self.assertEqual(result["sample_count"], 3)
        self.assertNotIn(wrong_source.record_id, result["evidence_ids"])
        self.assertNotIn(wrong_type.record_id, result["evidence_ids"])

    def test_lap_pacing_pattern_requires_comparable_complete_laps(self) -> None:
        record = CanonicalRecord.create(
            athlete_id="a", kind="activity",
            occurred_at=datetime(2026, 10, 26, tzinfo=UTC),
            data={
                "sport": "running", "duration_min": 22, "distance_m": 4000,
                "laps": [
                    {"distance_m": 1000, "duration_min": minutes}
                    for minutes in (5, 5, 6, 6)
                ],
            },
        )
        pattern = EndurancePerformanceService(
            "a", MemoryRecords([record])
        ).analyze_session(record.record_id)["lap_pacing_pattern"]
        self.assertEqual(pattern["status"], "descriptive")
        self.assertEqual(pattern["first_half_median"], 5)
        self.assertEqual(pattern["second_half_median"], 6)
        self.assertEqual(pattern["difference_percent"], 20)
        self.assertEqual(pattern["direction"], "second_half_metric_higher")

        with_hr = CanonicalRecord.create(
            athlete_id="a", kind="activity",
            occurred_at=datetime(2026, 10, 26, tzinfo=UTC),
            data={
                "sport": "running", "duration_min": 22, "distance_m": 4000,
                "laps": [
                    {"distance_m": 1000, "duration_min": duration, "avg_hr": hr}
                    for duration, hr in ((5, 140), (5, 142), (6, 150), (6, 152))
                ],
            },
        )
        paired = EndurancePerformanceService(
            "a", MemoryRecords([with_hr])
        ).analyze_session(with_hr.record_id)["analysis_sections"]["within_session_pattern"]
        self.assertEqual(paired["paired_lap_observations"]["avg_hr"], {
            "first_half_median": 141.0,
            "second_half_median": 151.0,
            "difference": 10.0,
        })
        self.assertIn("not prove fatigue", paired["limitation"])

        uneven = CanonicalRecord.create(
            athlete_id="a", kind="activity",
            occurred_at=datetime(2026, 10, 26, tzinfo=UTC),
            data={
                "sport": "running", "duration_min": 23, "distance_m": 4500,
                "laps": [
                    {"distance_m": distance, "duration_min": minutes}
                    for distance, minutes in ((1000, 5), (1000, 5), (1000, 6), (1500, 7))
                ],
            },
        )
        refused = EndurancePerformanceService(
            "a", MemoryRecords([uneven])
        ).analyze_session(uneven.record_id)["lap_pacing_pattern"]
        self.assertEqual(refused["status"], "insufficient")
        self.assertIn("distances differ", refused["reason"])

    def test_explicit_plan_actual_comparison_does_not_claim_completion(self) -> None:
        plan = CanonicalRecord.create(
            athlete_id="a",
            kind="training-plan",
            occurred_at=datetime(2026, 10, 20, tzinfo=UTC),
            data={
                "plan_id": "plan-1",
                "sessions": [
                    {
                        "session_id": "session-1",
                        "session_date": "2026-10-20",
                        "sport": "running",
                        "duration_min": 40,
                        "intensity": "easy",
                    }
                ],
            },
        )
        self.service.records.records.append(plan)
        result = self.service.compare_plan_actual(
            "plan-1", "session-1", self.running.record_id
        )
        self.assertEqual(result["duration_delta_min"], 10)
        self.assertIsNone(result["distance_delta_m"])
        self.assertTrue(result["same_sport"])
        self.assertNotIn("completed", result)

    def test_distance_only_plan_comparison_does_not_invent_time_target(self) -> None:
        plan = CanonicalRecord.create(
            athlete_id="a", kind="training-plan",
            occurred_at=datetime(2026, 10, 20, tzinfo=UTC),
            data={"plan_id": "distance-plan", "sessions": [{
                "session_id": "distance-session", "session_date": "2026-10-26",
                "sport": "running", "duration_min": None, "distance_m": 12000,
            }]},
        )
        self.service.records.records.append(plan)
        result = self.service.compare_plan_actual(
            "distance-plan", "distance-session", self.running.record_id
        )
        self.assertIsNone(result["duration_delta_min"])
        self.assertEqual(result["distance_delta_m"], -2000)
        self.assertEqual(result["planned"]["distance_m"], 12000)
        self.assertEqual(result["actual"]["distance_m"], 10000)


if __name__ == "__main__":
    unittest.main()
