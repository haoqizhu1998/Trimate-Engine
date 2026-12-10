from __future__ import annotations

import unittest
from contextlib import redirect_stdout
from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zoneinfo import ZoneInfo

from athlete_growth.adapters.storage import ProfileRegistry, SQLiteRecordStore, VaultLayout
from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.interfaces.cli import main as cli_main
from athlete_growth.interfaces.mcp import server


class CapabilityMCPTests(unittest.TestCase):
    def _call(self, home: Path, name: str, arguments: dict[str, object] | None = None):
        response = server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments or {}},
            },
            home,
        )
        assert response is not None
        return response["result"]

    def _init(self, home: Path) -> None:
        with redirect_stdout(StringIO()):
            result = cli_main.main(
                [
                    "init",
                    "--name",
                    "Synthetic Athlete",
                    "--timezone",
                    "Asia/Shanghai",
                    "--data-home",
                    str(home),
                ]
            )
        self.assertEqual(result, 0)

    def test_onboarding_and_read_capabilities(self) -> None:
        with TemporaryDirectory() as temporary:
            home = Path(temporary) / "vault"
            catalog = self._call(home, "get_capability_catalog")["structuredContent"]
            devices = next(
                item for item in catalog["capabilities"]
                if item["domain"] == "device_connections"
            )
            self.assertEqual(
                {item["id"] for item in devices["sources"]},
                {"garmin-cn", "garmin-global", "coros", "suunto",
                 "apple-health", "zepp", "huawei-health"},
            )
            self.assertEqual(
                next(item for item in devices["sources"] if item["id"] == "coros")[
                    "product_ingestion"
                ],
                "experimental_poll_requires_structured_mcp",
            )
            before = self._call(home, "get_onboarding_status")
            self.assertFalse(before["structuredContent"]["profile_ready"])
            self._init(home)
            after = self._call(home, "get_onboarding_status")
            self.assertTrue(after["structuredContent"]["profile_ready"])
            profile = self._call(home, "get_profile_summary")["structuredContent"]
            self.assertEqual(profile["timezone"], "Asia/Shanghai")
            self.assertNotIn("vault", str(profile))
            activities = self._call(home, "list_activities")["structuredContent"]
            self.assertEqual(activities["activities"], [])
            quality = self._call(home, "get_data_quality")["structuredContent"]
            self.assertEqual(quality["record_count"], 0)
            self.assertEqual(
                self._call(home, "list_training_plans")["structuredContent"]["plans"], []
            )

    def test_planned_fueling_uses_latest_approved_brick_and_recent_weight(self) -> None:
        with TemporaryDirectory() as temporary:
            home = Path(temporary) / "vault"
            self._init(home)
            athlete_id = ProfileRegistry(home / "config.toml").default_profile_id()
            assert athlete_id is not None
            store = SQLiteRecordStore(VaultLayout(home, athlete_id).database_file)
            now = datetime.now(UTC)
            store.save(CanonicalRecord.create(
                athlete_id=athlete_id, kind="body-weight",
                occurred_at=now - timedelta(days=91), data={"weight_kg": 68},
            ))
            sessions = [
                {"session_id": "bike", "session_date": "2026-12-01", "sport": "cycling",
                 "session_type": "brick", "intensity": "moderate", "duration_min": 100,
                 "session_order": 1, "brick_id": "brick-1"},
                {"session_id": "run", "session_date": "2026-12-01", "sport": "running",
                 "session_type": "brick", "intensity": "easy", "duration_min": 25,
                 "session_order": 2, "brick_id": "brick-1"},
                {"session_id": "swim", "session_date": "2026-12-01", "sport": "swimming",
                 "session_type": "aerobic", "intensity": "easy", "duration_min": 45,
                 "session_order": 3},
            ]
            store.save(CanonicalRecord.create(
                athlete_id=athlete_id, kind="training-plan", occurred_at=now,
                data={"plan_id": "plan-one", "goal_id": "goal-one", "version": 1,
                      "status": "approved", "sessions": sessions},
            ))
            no_weight = self._call(home, "preview_planned_fueling", {
                "plan_id": "plan-one", "session_id": "run",
            })["structuredContent"]
            self.assertIsNone(no_weight["fueling_preview"])
            self.assertEqual(no_weight["carbohydrate_practice_range_g_per_hour"], (30, 60))
            store.save(CanonicalRecord.create(
                athlete_id=athlete_id, kind="body-weight", occurred_at=now,
                data={"weight_kg": 70},
            ))
            preview = self._call(home, "preview_planned_fueling", {
                "plan_id": "plan-one", "session_id": "run",
            })["structuredContent"]
            self.assertEqual(preview["total_planned_duration_min"], 125)
            self.assertEqual([item["sport"] for item in preview["segments"]],
                             ["cycling", "running"])
            self.assertEqual(preview["weight_source"], "recent body-weight record")
            self.assertIsNone(preview["fueling_preview"]["plan"]["fluid_ml_per_hour"])
            self.assertFalse(preview["saved"])
            store.save(CanonicalRecord.create(
                athlete_id=athlete_id, kind="training-plan", occurred_at=now,
                data={"plan_id": "plan-two", "goal_id": "goal-one", "version": 2,
                      "status": "approved", "sessions": sessions},
            ))
            stale = self._call(home, "preview_planned_fueling", {
                "plan_id": "plan-one", "session_id": "run",
            })
            self.assertTrue(stale["isError"])

    def test_check_in_requires_exact_preview_and_is_idempotent(self) -> None:
        with TemporaryDirectory() as temporary:
            home = Path(temporary) / "vault"
            self._init(home)
            values = {
                "occurred_at": datetime.now(UTC).isoformat(),
                "fatigue": 3,
                "soreness": 2,
                "pain": 0,
                "mood": 7,
                "motivation": 8,
                "illness": False,
            }
            preview = self._call(home, "preview_check_in", values)["structuredContent"]
            self.assertTrue(preview["requires_confirmation"])
            changed = self._call(
                home,
                "confirm_check_in",
                {**values, "pain": 5, "preview_hash": preview["preview_hash"]},
            )
            self.assertTrue(changed["isError"])
            self.assertEqual(
                changed["structuredContent"]["error"], "check-in changed; preview it again"
            )
            first = self._call(
                home, "confirm_check_in", {**values, "preview_hash": preview["preview_hash"]}
            )["structuredContent"]
            second = self._call(
                home, "confirm_check_in", {**values, "preview_hash": preview["preview_hash"]}
            )["structuredContent"]
            self.assertEqual(first["record_id"], second["record_id"])
            history = self._call(home, "get_recent_check_ins", {"days": 90})[
                "structuredContent"
            ]
            self.assertEqual(history["status"], "observed")
            self.assertEqual(len(history["check_ins"]), 1)
            self.assertEqual(history["check_ins"][0]["responses"]["fatigue"], 3)

    def test_activity_list_filters_by_athlete_local_day(self) -> None:
        with TemporaryDirectory() as temporary:
            home = Path(temporary) / "vault"
            self._init(home)
            athlete_id = ProfileRegistry(home / "config.toml").default_profile_id()
            assert athlete_id is not None
            store = SQLiteRecordStore(VaultLayout(home, athlete_id).database_file)
            local_26 = CanonicalRecord.create(
                athlete_id=athlete_id, kind="activity",
                occurred_at=datetime(2026, 10, 25, 16, 30, tzinfo=UTC),
                data={"sport": "running", "duration_min": 40, "distance_m": 8000},
            )
            local_27 = CanonicalRecord.create(
                athlete_id=athlete_id, kind="activity",
                occurred_at=datetime(2026, 10, 26, 16, 30, tzinfo=UTC),
                data={"sport": "cycling", "duration_min": 50, "distance_m": 20000},
            )
            store.save(local_26)
            store.save(local_27)
            result = self._call(home, "list_activities", {"date": "2026-10-26"})[
                "structuredContent"
            ]
            self.assertEqual(result["calendar_date"], "2026-10-26")
            self.assertEqual(result["timezone"], "Asia/Shanghai")
            self.assertEqual(result["total_count"], 1)
            self.assertEqual(result["activities"][0]["record_id"], local_26.record_id)
            self.assertNotIn(local_27.record_id, str(result))
            yesterday = self._call(home, "list_activities", {"day": "yesterday"})[
                "structuredContent"
            ]
            expected_day = (
                datetime.now(UTC).astimezone(ZoneInfo("Asia/Shanghai")).date()
                - timedelta(days=1)
            )
            self.assertEqual(yesterday["calendar_date"], expected_day.isoformat())
            self.assertTrue(self._call(
                home, "list_activities", {"date": "2026-10-26", "day": "yesterday"}
            )["isError"])

    def test_activity_analysis_reads_current_private_record(self) -> None:
        with TemporaryDirectory() as temporary:
            home = Path(temporary) / "vault"
            self._init(home)
            athlete_id = ProfileRegistry(home / "config.toml").default_profile_id()
            assert athlete_id is not None
            store = SQLiteRecordStore(VaultLayout(home, athlete_id).database_file)
            record = CanonicalRecord.create(
                athlete_id=athlete_id,
                kind="activity",
                occurred_at=datetime.now(UTC),
                data={
                    "sport": "running",
                    "duration_min": 50,
                    "distance_m": 10000,
                    "laps": [{"duration_min": 25, "distance_m": 5000}],
                    "secret_route": "never exposed",
                },
            )
            store.save(record)
            analysis = self._call(home, "analyze_session", {"record_id": record.record_id})[
                "structuredContent"
            ]
            self.assertEqual(analysis["summary"], {"pace_min_per_km": 5.0})
            self.assertNotIn("secret_route", str(analysis))
            segment_page = self._call(home, "get_activity_segment_page", {
                "record_id": record.record_id, "offset": 0, "limit": 1,
            })["structuredContent"]
            self.assertEqual(segment_page["total_segments"], 1)
            self.assertEqual(segment_page["segments"][0]["index"], 1)
            self.assertNotIn("secret_route", str(segment_page))
            baseline = self._call(home, "get_sport_baseline", {"sport": "running"})[
                "structuredContent"
            ]
            self.assertEqual(baseline["status"], "insufficient")
            load = self._call(home, "get_training_load_context", {"sport": "running"})[
                "structuredContent"
            ]
            self.assertEqual(load["sports"][0]["sessions_7d"], 1)
            self.assertIsNone(load["sports"][0]["load_7d"])
            self.assertNotIn("secret_route", str(load))
            progress = self._call(
                home, "get_sport_progress_context", {"sport": "running"}
            )["structuredContent"]
            self.assertEqual(len(progress["sports"][0]["weeks"]), 6)
            self.assertEqual(progress["sports"][0]["fitness_trend"], "not_determined")
            self.assertNotIn("secret_route", str(progress))
            missing = self._call(home, "get_activity_detail", {"record_id": "missing"})
            self.assertTrue(missing["isError"])
            self.assertEqual(
                missing["structuredContent"]["error"], "current activity record not found"
            )

    def test_check_in_preview_is_bound_to_one_profile(self) -> None:
        with TemporaryDirectory() as temporary:
            first_home = Path(temporary) / "first"
            second_home = Path(temporary) / "second"
            self._init(first_home)
            self._init(second_home)
            values = {
                "occurred_at": "2026-10-27T08:00:00+08:00",
                "fatigue": 3,
                "soreness": 2,
                "pain": 0,
                "mood": 7,
                "motivation": 8,
                "illness": False,
            }
            preview = self._call(first_home, "preview_check_in", values)["structuredContent"]
            cross_profile = self._call(
                second_home,
                "confirm_check_in",
                {**values, "preview_hash": preview["preview_hash"]},
            )
            self.assertTrue(cross_profile["isError"])
            self.assertEqual(
                cross_profile["structuredContent"]["error"],
                "check-in changed; preview it again",
            )

    def test_preview_only_guidance_and_bounded_inputs(self) -> None:
        with TemporaryDirectory() as temporary:
            home = Path(temporary) / "vault"
            recovery = self._call(
                home,
                "assess_return_to_training",
                {
                    "body_area": "knee",
                    "started_on": "2026-10-20",
                    "pain": 8,
                    "swelling": True,
                    "normal_daily_function": False,
                    "stable_days": 0,
                },
            )["structuredContent"]
            self.assertTrue(recovery["requires_professional_review"])
            stable_recovery = self._call(
                home,
                "assess_return_to_training",
                {
                    "body_area": "calf", "started_on": "2026-10-20", "pain": 1,
                    "swelling": False, "normal_daily_function": True, "stable_days": 10,
                    "worsened_during_or_after": False, "pain_next_day": 1,
                },
            )["structuredContent"]
            self.assertEqual(stable_recovery["stage"], 2)
            self.assertIsNone(stable_recovery["allowed_load_pct"])
            fueling = self._call(
                home,
                "preview_fueling_plan",
                {"weight_kg": 70, "duration_min": 90, "intensity": "moderate", "is_race": False},
            )["structuredContent"]
            self.assertFalse(fueling["saved"])
            logistics = self._call(
                home,
                "preview_fueling_logistics",
                {
                    "duration_min": 120,
                    "declared_tested_carbs_g_per_hour": 60,
                    "carbs_per_serving_g": 30,
                    "available_servings": 4,
                    "opportunity_times_min": [30, 60, 90, 120],
                },
            )["structuredContent"]
            self.assertTrue(logistics["meets_declared_target"])
            strategy = self._call(
                home,
                "preview_race_strategy",
                {
                    "sport": "running",
                    "event_name": "Synthetic 10K",
                    "event_date": "2026-12-01",
                    "distance_km": 10,
                    "target_finish_min": 55,
                },
            )["structuredContent"]
            self.assertFalse(strategy["saved"])
            self.assertIn("unverified", " ".join(strategy["strategy"]["data_gaps"]))
            unsupported = self._call(
                home,
                "preview_race_strategy",
                {
                    "sport": "triathlon",
                    "event_name": "Synthetic Triathlon",
                    "event_date": "2026-12-01",
                    "distance_km": 51.5,
                    "target_finish_min": 180,
                },
            )
            self.assertTrue(unsupported["isError"])
            self.assertIn("running only", unsupported["structuredContent"]["error"])
            segments = self._call(
                home,
                "preview_race_segments",
                {
                    "sport": "cycling",
                    "event_name": "Synthetic Ride",
                    "event_date": "2026-12-01",
                    "segments": [
                        {"sport": "cycling", "distance_km": 40, "target_duration_min": 80}
                    ],
                    "course_context": {"wind_kph": 15},
                    "fueling": {
                        "declared_tested_carbs_g_per_hour": 70,
                        "carbs_per_serving_g": 30,
                        "available_servings": 3,
                        "opportunity_times_min": [20, 40, 60],
                    },
                },
            )["structuredContent"]
            self.assertEqual(segments["segments"][0]["derived_target"], {
                "speed_km_per_hour": 30.0
            })
            self.assertEqual(segments["fueling_review"]["accessible_servings"], 3)
            self.assertFalse(segments["fueling_review"]["meets_declared_target"])
            insight = self._call(
                home,
                "analyze_response_samples",
                {
                    "stimulus_name": "weekly minutes",
                    "outcome_name": "10K time",
                    "samples": [[100, 60], [120, 58], [140, 56]],
                },
            )["structuredContent"]
            self.assertEqual(insight["sample_size"], 3)
            rejected = self._call(home, "list_activities", {"limit": 1000})
            self.assertTrue(rejected["isError"])
            blocked_path = self._call(
                home, "preview_race_strategy", {"event_file": "/private/secret"}
            )
            self.assertTrue(blocked_path["isError"])

    def test_sync_write_tool_calls_existing_bounded_host_operation(self) -> None:
        with patch.object(
            server.capability_mcp.operations, "run_automation_once", return_value={"processed": 1}
        ) as run:
            result = self._call(Path("/private/synthetic"), "run_sync_now")
        self.assertEqual(result["structuredContent"], {"processed": 1})
        self.assertTrue(run.call_args.kwargs["force"])


if __name__ == "__main__":
    unittest.main()
