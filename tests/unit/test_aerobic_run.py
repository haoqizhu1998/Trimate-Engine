from __future__ import annotations

import json
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

from athlete_growth.application.performance import EndurancePerformanceService
from athlete_growth.application.report.training_week import summarize_training_week
from athlete_growth.domain.records import CanonicalRecord


class Records:
    def __init__(self, records):
        self.records = records

    def list_current(self, athlete_id, *, kind=None):
        return [
            r
            for r in self.records
            if r.athlete_id == athlete_id and (kind is None or r.kind == kind)
        ]


class Trace:
    def __init__(self, intervals, laps=None, *, truncated=False):
        self.value = {
            "analysis_intervals": intervals,
            "lap_intervals": laps or [],
            "intervals_truncated": truncated,
            "windows": [],
        }

    def read(self, record):
        return self.value


def fixture(*, late_hr=140, late_speed=3.0, late_grade=0, late_temp=20):
    intervals = [
        {
            "start_sec": i * 10,
            "end_sec": (i + 1) * 10,
            "distance_m": 30.0 if i < 180 else late_speed * 10,
            "avg_hr": 140 if i < 180 else late_hr,
            "min_hr": 140 if i < 180 else late_hr,
            "max_hr": 140 if i < 180 else late_hr,
            "recorded_grade_percent": 0 if i < 180 else late_grade,
            "device_temperature_c": 20 if i < 180 else late_temp,
            "timer_active": True,
            "quality_flags": [],
        }
        for i in range(360)
    ]
    laps = [
        {
            "index": i + 1,
            "duration_min": 5,
            "distance_m": sum(r["distance_m"] for r in intervals[i * 30 : (i + 1) * 30]),
            "avg_hr": 140 if i < 6 else late_hr,
            "elevation_gain_m": 0,
            "elevation_loss_m": 0,
            "avg_temperature_c": 20 if i < 6 else late_temp,
        }
        for i in range(12)
    ]
    data = {
        "sport": "running",
        "session_type": "aerobic",
        "duration_min": 60,
        "distance_m": sum(r["distance_m"] for r in intervals),
        "laps": laps,
    }
    bounds = [{"index": i + 1, "start_sec": i * 300, "end_sec": (i + 1) * 300} for i in range(12)]
    return data, Trace(intervals, bounds)


def service(data, trace=None):
    record = CanonicalRecord.create(
        athlete_id="synthetic",
        kind="activity",
        occurred_at=datetime(2026, 12, 1, tzinfo=UTC),
        data=data,
    )
    return EndurancePerformanceService("synthetic", Records([record]), context_reader=trace), record


class AerobicRunTests(unittest.TestCase):
    def test_report_marks_fit_series_only_when_used(self):
        data, trace = fixture()
        data["recorded_sample_count"] = 361
        for reader, used in ((trace, True), (None, False)):
            with self.subTest(used=used):
                engine, record = service(data, reader)
                result = engine.analyze_session(record.record_id)
                evidence = result["structured_report"]["evidence_and_gaps"]
                self.assertEqual(evidence["sample_series_analyzed"], used)
                self.assertEqual("not yet analyzed" in " ".join(result["data_gaps"]), not used)

    def test_one_activity_read_per_report_and_no_cross_request_cache(self):
        data, trace = fixture()
        engine, record = service(data, trace)
        engine.records.list_current = Mock(side_effect=[[record], []])
        trace.read = Mock(wraps=trace.read)
        result = engine.analyze_session(record.record_id)
        self.assertIn("aerobic_run_analysis", result)
        engine.records.list_current.assert_called_once_with("synthetic", kind="activity")
        trace.read.assert_called_once_with(record)
        with self.assertRaisesRegex(ValueError, "current activity record not found"):
            engine.analyze_session(record.record_id)

    def test_week_uses_one_activity_read_and_same_execution_as_session(self):
        data, trace = fixture()
        engine, record = service(data, trace)
        other = CanonicalRecord.create(
            athlete_id="synthetic", kind="activity",
            occurred_at=record.occurred_at - timedelta(days=1), data=data,
        )
        engine.records.records.append(other)
        expected = engine.analyze_session(record.record_id)
        engine.records.list_current = Mock(wraps=engine.records.list_current)
        trace.read = Mock(wraps=trace.read)
        week = summarize_training_week(
            "synthetic", engine.records, end_date=record.occurred_at.date(),
            timezone_name="UTC", context_reader=trace,
        )
        engine.records.list_current.assert_called_once_with("synthetic", kind="activity")
        self.assertEqual(trace.read.call_count, 2)
        self.assertEqual(week["activity_count"], 2)
        workout = week["workouts"][-1]
        self.assertEqual(workout["summary"], expected["summary"])
        self.assertEqual(workout["execution_judgement"],
                         expected["type_specific_execution"]["judgement"])

    def test_public_environment_only_exposes_known_numeric_fields(self):
        data, trace = fixture()
        trace.value["windows"] = [{
            "offset_min": 0, "device_temperature_c_median": 20.0,
            "private_extension": "private_marker", "altitude_start_m": {"x": "private_marker"},
        }]
        engine, record = service(data, trace)
        for read in (engine.get_activity_detail, engine.analyze_session):
            result = read(record.record_id)
            self.assertEqual(result["environment_context"]["time_windows"],
                             [{"offset_min": 0, "device_temperature_c_median": 20.0}])
            for field in ("private_marker", "analysis_intervals", "_analysis_trace"):
                self.assertNotIn(field, json.dumps(result))

    def test_malformed_sport_does_not_crash_or_leak_extra_fields(self):
        data, trace = fixture()
        data["sport"] = {"unexpected": "synthetic_private"}
        engine, record = service(data, trace)
        result = engine.analyze_session(record.record_id)
        self.assertNotIn("aerobic_run_analysis", result)
        self.assertNotIn("synthetic_private", json.dumps(result))

    def test_pace_and_hr_targets_are_separate_and_conflict_is_explicit(self):
        data, trace = fixture(late_hr=155)
        p, _ = self.profile(
            data,
            trace,
            {
                "target_hr_max_bpm": 145,
                "target_pace_min_per_km": 5,
                "target_pace_max_per_km": 6,
                "target_source": "user_declared",
            },
        )
        self.assertEqual(p["pace_target_comparison"]["time_in_target_percent"], 100)
        self.assertEqual(p["target_comparison"]["time_in_target_percent"], 50)
        self.assertIn("pace_target_met_but_hr_exceeded", p["target_conflicts"])

    def test_aligned_grade_keeps_recorded_and_estimated_provenance(self):
        data, trace = fixture()
        for row in trace.value["analysis_intervals"]:
            row["net_grade_percent_estimate"] = 0.2
        engine, record = service(data, trace)
        aligned = engine.get_activity_segment_page(record.record_id)["segments"][0][
            "aligned_environment"
        ]
        self.assertEqual(aligned["recorded_grade_percent"], 0)
        self.assertAlmostEqual(aligned["estimated_net_grade_percent"], 0.2)
        self.assertEqual(
            aligned["grade_sources"], ["device_recorded", "altitude_distance_estimate"]
        )

    def test_small_unrecorded_edge_is_disclosed_without_discarding_late_observations(self):
        data, trace = fixture()
        first = trace.value["analysis_intervals"][0]
        first.update(start_sec=5, distance_m=15)
        trace.value["trace_quality_flags"] = ["lap_bounds_outside_record_coverage"]
        p, _ = self.profile(data, trace)
        self.assertNotEqual(
            p["core_dimensions"]["late_endurance_maintenance"]["status"], "insufficient"
        )
        self.assertAlmostEqual(p["coverage"]["unassessed_active_sec"], 5)

    def test_rolling_grade_cannot_cancel_into_flat_terrain(self):
        data, trace = fixture()
        for index, row in enumerate(trace.value["analysis_intervals"]):
            if index >= 180:
                row["recorded_grade_percent"] = 6 if index % 2 else -6
        p, _ = self.profile(data, trace, {"main_start_sec": 0, "main_end_sec": 3600})
        self.assertEqual(
            p["core_dimensions"]["late_endurance_maintenance"]["status"], "context_confounded"
        )
        self.assertEqual(p["decoupling"]["status"], "not_assessed")

    def test_one_selected_pair_cannot_manufacture_independent_halves(self):
        data, trace = fixture()
        p, _ = self.profile(data, trace, {"main_start_sec": 0, "main_end_sec": 10})
        self.assertEqual(
            p["core_dimensions"]["late_endurance_maintenance"]["status"], "insufficient"
        )
        self.assertEqual(p["decoupling"]["status"], "not_assessed")

    def test_summary_only_observations_preserve_summary_not_fake_zero(self):
        data = {"sport": "running", "distance_m": 10000, "duration_min": 60, "avg_hr": 140}
        p, _ = self.profile(data)
        self.assertEqual(p["data_basis"], "summary_only")
        self.assertEqual(p["observations"]["distance_m"], 10000)
        self.assertEqual(p["coverage"]["output_coverage_percent"], 0)

    def test_aerobic_history_limits_candidates_and_excludes_known_mismatches(self):
        data, trace = fixture()
        data["route_id"] = "synthetic-route-A"
        data["avg_temperature_c"] = 20
        engine, record = service(data, trace)
        for i in range(1, 9):
            previous = {**data, "route_id": "synthetic-route-B" if i == 1 else "synthetic-route-A"}
            engine.records.records.append(
                CanonicalRecord.create(
                    athlete_id="synthetic",
                    kind="activity",
                    occurred_at=record.occurred_at - timedelta(days=i),
                    data=previous,
                )
            )
        result = engine.analyze_session(record.record_id)["aerobic_run_analysis"]
        history = result["history_reference"]
        self.assertEqual(history["sample_count"], 5)
        self.assertTrue(all(r["same_recorded_route"] for r in history["sessions"]))
        self.assertNotIn("fitness_improved", json.dumps(history))

    def test_boundary_crossing_hr_pairs_do_not_become_target_time(self):
        data, trace = fixture()
        for row in trace.value["analysis_intervals"]:
            row.update(avg_hr=140, min_hr=130, max_hr=150)
        p, _ = self.profile(
            data, trace, {"target_hr_max_bpm": 145, "target_source": "user_declared"}
        )
        self.assertIsNone(p["target_comparison"]["time_in_target_percent"])
        self.assertEqual(p["core_dimensions"]["intensity_control"]["status"], "unknown")

    def test_absent_elevation_cannot_turn_into_zero_ascent(self):
        data, trace = fixture()
        p, _ = self.profile(data, trace)
        self.assertIsNone(p["observations"]["ascent_m"])

    def test_reported_pain_routes_next_actions_to_risk_review(self):
        p, _ = self.profile(context={"pain": 4})
        self.assertEqual(p["next_actions"][0]["action"], "review_reported_pain_before_training")

    def profile(self, data=None, trace=None, context=None):
        if data is None:
            data, trace = fixture()
        engine, record = service(data, trace)
        kwargs = {"aerobic_context": context} if context is not None else {}
        result = engine.analyze_session(record.record_id, **kwargs)
        self.assertIn("aerobic_run_analysis", result)
        return result["aerobic_run_analysis"], result

    def test_three_equal_core_dimensions_include_late_endurance(self):
        profile, report = self.profile()
        self.assertEqual(
            profile["core_dimension_order"],
            ["intensity_control", "process_stability", "late_endurance_maintenance"],
        )
        self.assertTrue(
            all(row["priority"] == "core" for row in profile["core_dimensions"].values())
        )
        self.assertEqual(
            report["structured_report"]["sections"]["training_summary"]["core_dimensions"],
            profile["core_dimensions"],
        )
        self.assertNotIn("overall_score", profile)

    def test_missing_target_cannot_infer_low_intensity_from_average_hr(self):
        profile, _ = self.profile()
        self.assertEqual(profile["core_dimensions"]["intensity_control"]["status"], "unknown")
        self.assertIsNone(profile["target_comparison"]["time_in_target_percent"])

    def test_declared_target_time_coverage_uses_trace_not_lap_means(self):
        data, trace = fixture(late_hr=155)
        p, _ = self.profile(
            data, trace, {"target_hr_max_bpm": 145, "target_source": "user_declared"}
        )
        self.assertEqual(p["target_comparison"]["time_in_target_percent"], 50)
        self.assertEqual(p["target_comparison"]["hr_coverage_percent"], 100)
        self.assertEqual(
            p["core_dimensions"]["intensity_control"]["status"], "observed_target_exceedance"
        )

    def test_no_heart_rate_means_no_zero_or_invented_compliance(self):
        data, trace = fixture()
        for r in trace.value["analysis_intervals"]:
            for k in ("avg_hr", "min_hr", "max_hr"):
                r.pop(k)
        p, _ = self.profile(
            data, trace, {"target_hr_max_bpm": 145, "target_source": "user_declared"}
        )
        self.assertEqual(p["target_comparison"]["hr_coverage_percent"], 0)
        self.assertIsNone(p["target_comparison"]["time_in_target_percent"])
        self.assertIsNone(p["observations"]["avg_hr"])

    def test_lap_only_means_do_not_become_time_in_zone(self):
        data, _ = fixture(late_hr=155)
        p, _ = self.profile(
            data, None, {"target_hr_max_bpm": 145, "target_source": "user_declared"}
        )
        self.assertIsNone(p["target_comparison"]["time_in_target_percent"])
        self.assertEqual(p["data_basis"], "device_lap_averages")

    def test_weighted_average_handles_unequal_laps(self):
        data = {
            "sport": "running",
            "session_type": "aerobic",
            "duration_min": 10,
            "distance_m": 1800,
            "laps": [
                {"duration_min": 1, "distance_m": 180, "avg_hr": 120},
                {"duration_min": 9, "distance_m": 1620, "avg_hr": 160},
            ],
        }
        p, _ = self.profile(data)
        self.assertEqual(p["observations"]["avg_hr"], 156)
        self.assertAlmostEqual(p["observations"]["pace_min_per_km"], 10 / 1.8, places=3)

    def test_thermal_change_blocks_causal_late_judgement_and_decoupling(self):
        data, trace = fixture(late_hr=155, late_temp=27)
        p, _ = self.profile(data, trace, {"main_start_sec": 0, "main_end_sec": 3600})
        late = p["core_dimensions"]["late_endurance_maintenance"]
        self.assertEqual(late["status"], "context_confounded")
        self.assertEqual(late["evidence"]["heart_rate_change_bpm"], 15)
        self.assertEqual(p["decoupling"]["status"], "not_assessed")

    def test_late_hill_does_not_become_endurance_failure(self):
        data, trace = fixture(late_speed=2.7, late_grade=3)
        p, _ = self.profile(data, trace)
        self.assertEqual(
            p["core_dimensions"]["late_endurance_maintenance"]["status"], "context_confounded"
        )

    def test_decoupling_uses_explicit_main_scope_without_pass_fail_cutoff(self):
        data, trace = fixture(late_hr=147)
        p, _ = self.profile(data, trace, {"main_start_sec": 0, "main_end_sec": 3600})
        self.assertEqual(p["decoupling"]["status"], "calculated")
        self.assertAlmostEqual(
            p["decoupling"]["difference_percent"], (1 - 140 / 147) * 100, places=2
        )
        self.assertNotIn("passed", p["decoupling"])
        self.assertNotIn("economy_improved", json.dumps(p))

    def test_progressive_output_does_not_become_a_decoupling_result(self):
        data, trace = fixture(late_speed=4)
        p, _ = self.profile(data, trace, {"main_start_sec": 0, "main_end_sec": 3600})
        self.assertEqual(p["decoupling"]["status"], "not_assessed")
        self.assertIsNone(p["decoupling"]["difference_percent"])
        self.assertIn("output_not_stable", p["decoupling"]["unmet_conditions"])
        self.assertGreater(
            p["core_dimensions"]["late_endurance_maintenance"]["evidence"]["output_change_percent"],
            30,
        )

    def test_equal_half_averages_cannot_hide_large_output_fluctuations(self):
        data, trace = fixture()
        for i, row in enumerate(trace.value["analysis_intervals"]):
            row["distance_m"] = 10 if i % 2 else 50
        p, _ = self.profile(data, trace, {"main_start_sec": 0, "main_end_sec": 3600})
        self.assertEqual(p["decoupling"]["status"], "not_assessed")
        self.assertIn("output_not_stable", p["decoupling"]["unmet_conditions"])
        self.assertEqual(
            p["core_dimensions"]["late_endurance_maintenance"]["evidence"]["output_change_percent"],
            0,
        )

    def test_decoupling_explains_actual_unmet_conditions(self):
        data, trace = fixture(late_temp=27)
        p, _ = self.profile(data, trace)
        self.assertIn("explicit_main_required", p["decoupling"]["unmet_conditions"])
        self.assertIn("environment_not_comparable", p["decoupling"]["unmet_conditions"])
        self.assertNotIn("heart_rate_coverage_insufficient", p["decoupling"]["unmet_conditions"])

    def test_assessed_decoupling_exposes_passed_eligibility_without_fitness_score(self):
        data, trace = fixture(late_hr=147)
        p, _ = self.profile(data, trace, {"main_start_sec": 0, "main_end_sec": 3600})
        self.assertEqual(p["decoupling"]["unmet_conditions"], [])
        self.assertEqual(p["decoupling"]["eligibility"]["output_speed_cv_percent"], 0)
        self.assertNotIn("fitness_score", p["decoupling"])

    def test_unsegmented_run_does_not_invent_warmup_or_main_set(self):
        p, _ = self.profile()
        self.assertEqual(p["scope"]["source"], "full_recorded_run_unsegmented")
        self.assertEqual(p["decoupling"]["status"], "not_assessed")

    def test_paused_gap_or_truncated_trace_cannot_claim_full_late_maintenance(self):
        for flag in ("record_gap", "timer_transition"):
            data, trace = fixture()
            trace.value["analysis_intervals"][200]["quality_flags"] = [flag]
            p, _ = self.profile(data, trace)
            self.assertNotEqual(
                p["core_dimensions"]["late_endurance_maintenance"]["status"], "output_maintained"
            )
        data, trace = fixture()
        trace.value["intervals_truncated"] = True
        p, _ = self.profile(data, trace)
        self.assertEqual(
            p["core_dimensions"]["late_endurance_maintenance"]["status"], "insufficient"
        )

    def test_all_laps_participate_and_internal_trace_never_leaks(self):
        data = {
            "sport": "running",
            "session_type": "aerobic",
            "duration_min": 240,
            "distance_m": 43200,
            "laps": [
                {"duration_min": 1, "distance_m": 180, "avg_hr": 140 if i < 200 else 170}
                for i in range(240)
            ],
        }
        p, report = self.profile(data)
        self.assertEqual(p["coverage"]["source_lap_count"], 240)
        self.assertGreater(
            p["core_dimensions"]["late_endurance_maintenance"]["evidence"]["heart_rate_change_bpm"],
            0,
        )
        self.assertEqual(len(report["lap_splits"]), 200)
        self.assertNotIn("analysis_intervals", json.dumps(report))

    def test_paged_lap_has_only_timestamp_aligned_fit_environment(self):
        data, trace = fixture(late_temp=27)
        engine, record = service(data, trace)
        page = engine.get_activity_segment_page(record.record_id)
        self.assertIn("aligned_environment", page["segments"][6])
        self.assertEqual(page["segments"][6]["aligned_environment"]["device_temperature_c"], 27)
        self.assertNotIn("analysis_intervals", json.dumps(page))

    def test_invalid_context_rejected_without_saving_any_record(self):
        data, trace = fixture()
        engine, record = service(data, trace)
        for context in (
            {"target_hr_max_bpm": 145},
            {"rpe": True},
            {"rpe": 11},
            {"main_start_sec": 10},
            {"main_start_sec": 50, "main_end_sec": 10},
            {"main_start_sec": 0, "main_end_sec": 4000},
            {"made_up": 1},
        ):
            with self.subTest(context=context), self.assertRaises(ValueError):
                engine.analyze_session(record.record_id, aerobic_context=context)
        self.assertEqual(len(engine.records.records), 1)

    def test_other_sports_and_explicit_interval_runs_keep_original_analysis(self):
        for sport, session_type in (("cycling", "aerobic"), ("running", "interval")):
            data, trace = fixture()
            data.update(sport=sport, session_type=session_type)
            engine, record = service(data, trace)
            result = engine.analyze_session(record.record_id)
            self.assertNotIn("aerobic_run_analysis", result)


if __name__ == "__main__":
    unittest.main()
