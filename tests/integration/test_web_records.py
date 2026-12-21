"""Local Web projections over isolated, synthetic athlete vaults."""

from __future__ import annotations

import json
import unittest
from contextlib import redirect_stdout
from datetime import UTC, datetime, time, timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zoneinfo import ZoneInfo

from athlete_growth.adapters.storage import (
    ProfileRegistry,
    SQLiteAutomationRepository,
    SQLiteRecordStore,
    VaultLayout,
)
from athlete_growth.domain.automation import NotificationMode, SyncSubscription
from athlete_growth.domain.records import CanonicalRecord, EvidenceRef
from athlete_growth.interfaces.cli import main as cli
from athlete_growth.interfaces.web.records import dashboard, revision, session


class WebRecordsTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name) / "vault #1"
        self.zone = ZoneInfo("Asia/Shanghai")
        self.today = datetime.now(self.zone).date()
        self.zero = datetime.combine(self.today, time.min, self.zone).astimezone(UTC)
        with redirect_stdout(StringIO()):
            self.assertEqual(cli.main([
                "init", "--name", "Hidden name", "--timezone", self.zone.key,
                "--data-home", str(self.home),
            ]), 0)
        self.owner = ProfileRegistry(self.home / "config.toml").default_profile_id()
        self.file = VaultLayout(self.home, self.owner).database_file

    def add(self, kind, data, *, when=None, owner=None):
        item = CanonicalRecord.create(
            athlete_id=owner or self.owner, kind=kind, occurred_at=when or self.zero, data=data,
        )
        self.store.save(item)
        return item

    def test_dashboard_change_marker_tracks_only_effective_records_in_this_profile(self):
        self.store = SQLiteRecordStore(self.file)
        before = dashboard(self.home, all_history=True)["revision"]
        self.assertEqual(before, revision(self.home))
        self.add("activity", {"sport": "running"}, owner="different")
        self.assertEqual(before, revision(self.home))
        saved = self.add("daily-summary", {"steps": 85})
        after = revision(self.home)
        self.assertNotEqual(before, after)
        self.assertEqual(after, dashboard(self.home, all_history=True)["revision"])
        self.store.retire(saved.record_id)
        self.assertNotEqual(after, revision(self.home))

    def test_initial_profile_and_missing_profile_never_initialize_or_migrate(self):
        self.file.chmod(0o400)
        before = self.file.stat().st_mtime_ns
        state = dashboard(self.home)
        self.assertEqual(state["activities"], [])
        self.assertEqual(state["today"]["risk"], "unknown")
        self.assertFalse(state["today"]["check_in"])
        self.assertIsNone(state["today"]["sleep_hours"])
        self.assertEqual(state["sync"]["status"], "unknown")
        self.assertEqual(self.file.stat().st_mtime_ns, before)
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o400)
        with self.assertRaises(ValueError):
            session(self.home, "unknown")
        with self.assertRaises(RuntimeError):
            dashboard(self.home / "missing")
        self.assertFalse((self.home / "missing").exists())

    def test_current_projection_local_window_wellness_and_sync(self):
        self.store = SQLiteRecordStore(self.file)
        self.add("daily-summary", {"resting_hr": 51, "steps": 205, "raw": "not-for-web"})
        self.add("sleep", {"calendar_date": self.today.isoformat(), "sleep_seconds": 26100},
                 when=self.zero - timedelta(hours=1))
        self.add("hrv", {"last_night_avg_ms": 52}, when=self.zero - timedelta(days=1))
        self.add("check-in", {"pain": 8, "notes": "not-for-web"})
        self.add("activity", {"sport": "run"}, when=self.zero - timedelta(days=365))
        start = self.zero - timedelta(days=364)
        ride = self.add("activity", {"sport": "road_biking", "distance_m": 8000,
                                     "duration_min": 20}, when=start)
        self.add("activity", {"sport": "run"}, owner="other")
        old = self.add("activity", {"sport": "run", "distance_m": 4500})
        revised = CanonicalRecord.create(
            athlete_id=self.owner, kind="activity", occurred_at=self.zero,
            data={"sport": "road_running", "name": "not-for-web", "duration_min": 25,
                  "distance_m": 5000, "lat": 0, "lon": 1}, supersedes_id=old.record_id,
        )
        self.store.correct(old.record_id, revised)
        auto = SQLiteAutomationRepository(self.file)
        sub = SyncSubscription(self.owner, "garmin-cn", 30, 3, NotificationMode.OFF, 20, True)
        run = auto.start_sync_run(sub, now=self.zero, reason="manual")
        auto.fail_sync_run(run.run_id, error="not-for-web", completed_at=self.zero)
        state = dashboard(self.home)
        self.assertEqual(state["timezone"], self.zone.key)
        self.assertEqual(state["date"], self.today.isoformat())
        self.assertEqual(state["start_date"], start.astimezone(self.zone).date().isoformat())
        self.assertEqual(state["sync"]["status"], "failed")
        self.assertEqual(state["sync"]["at"], self.zero.astimezone(self.zone).isoformat())
        self.assertEqual(state["today"]["risk"], "high")
        self.assertTrue(state["today"]["actions"])
        self.assertIsNone(state["today"]["hrv_ms"])
        self.assertEqual(state["today"]["sleep_hours"], 7.25)
        self.assertEqual(state["today"]["resting_hr"], 51)
        self.assertEqual(
            [a["id"] for a in state["activities"]], [revised.record_id, ride.record_id]
        )
        self.assertEqual(state["activities"][0]["time"], "00:00")
        self.assertEqual(state["activities"][0]["pace_min_per_km"], 5)
        self.assertEqual(state["activities"][1]["speed_km_per_hour"], 24)
        for field in ("not-for-web", self.owner, "Hidden name", '"lat"', '"lon"'):
            self.assertNotIn(field, json.dumps(state, allow_nan=False))

    def test_latest_approved_plan_and_recorded_outcome(self):
        self.store = SQLiteRecordStore(self.file)
        for version, status in ((1, "approved"), (2, "approved"), (3, "draft")):
            self.add("training-plan", {
                "goal_id": "goal", "plan_id": str(version), "version": version,
                "status": status, "sessions": [
                    {"session_date": self.today.isoformat(), "session_id": "a", "sport": "run",
                     "intensity": "easy", "duration_min": version * 10, "objective": "secret"},
                    {"session_date": "2000-01-01", "sport": "cycling"},
                ],
            })
        self.add("plan-execution:2:a", {"plan_id": "2", "session_id": "a", "status": "completed"})
        plans = dashboard(self.home)["plans"]
        self.assertEqual(len(plans), 1)
        self.assertEqual(plans[0]["duration_min"], 20)
        self.assertEqual(plans[0]["status"], "completed")
        self.assertNotIn("secret", json.dumps(plans))

    def test_session_pages_all_laps_and_rejects_other_owners_and_retired_records(self):
        self.store = SQLiteRecordStore(self.file)
        other = self.add("activity", {"sport": "run"}, owner="other")
        retired = self.add("activity", {"sport": "running"})
        self.store.retire(retired.record_id)
        for item in (other, retired, self.add("daily-summary", {"steps": 135})):
            with self.assertRaises(ValueError):
                session(self.home, item.record_id)
        run = self.add("activity", {
            "sport": "running", "distance_m": 20300, "duration_min": 101.5,
            "name": "private-name", "laps": [
                {"durationSeconds": 30, "distanceMeters": 100, "avgHr": 142,
                 "location": "private-location"} for _ in range(203)
            ],
        })
        with patch("athlete_growth.interfaces.web.records.StoredFitContextReader.read",
                   return_value={}) as read:
            result = session(self.home, run.record_id)
            read.assert_called_once()
        self.assertEqual(len(result["laps"]), 203)
        self.assertTrue(result["laps_complete"])
        self.assertEqual(result["laps"][-1]["index"], 203)
        self.assertEqual(result["laps"][-1]["pace_min_per_km"], 5)
        self.assertEqual(result["laps"][100]["avg_hr"], 142)
        self.assertEqual(len(result["feedback"]), 3)
        self.assertNotIn("private-", json.dumps(result, allow_nan=False))

    def test_missing_or_partial_laps_never_create_comparison(self):
        self.store = SQLiteRecordStore(self.file)
        swim = self.add("activity", {"sport": "swimming", "duration_min": 10, "distance_m": 500})
        summary = session(self.home, swim.record_id)
        self.assertEqual(summary["laps"], [])
        self.assertFalse(summary["laps_complete"])
        self.assertTrue(summary["gaps"])
        self.assertEqual(summary["activity"]["pace_min_per_100m"], 2)
        partial = self.add("activity", {"sport": "cycling", "lap_count": 40, "laps": [{}]})
        result = session(self.home, partial.record_id)
        self.assertEqual(len(result["laps"]), 1)
        self.assertFalse(result["laps_complete"])
        self.assertIsNone(result["laps"][0]["distance_m"])
        self.assertTrue(any("40" in message for message in result["gaps"]))

    def test_log_is_complete_across_years_without_raw_evidence_or_future_rows(self):
        self.store = SQLiteRecordStore(self.file)
        start = self.zero - timedelta(days=1096)
        early = CanonicalRecord.create(
            athlete_id=self.owner, kind="activity", occurred_at=start, data={
                "name": "Morning hills", "sport": "hiking", "duration_min": 55,
                "elevation_gain_m": 376, "device_id": "redacted", "avg_temperature_c": -2,
                "steps": 6800, "position_long": 340, "pool_length_m": None,
                "samples": [{"latitude": "redacted"}],
            }, evidence=(EvidenceRef("garmin-cn", "redacted", self.zero),),
        )
        self.store.save(early)
        self.add("activity", {"sport": "cycling"}, when=self.zero + timedelta(days=1))
        self.add("activity", {"sport": "cycling"}, owner="redacted")
        retired = self.add("activity", {"name": "redacted"})
        self.store.retire(retired.record_id)
        recent = self.add("activity", {"sport": "trail_running", "name": "A run"})
        short = dashboard(self.home)
        self.assertEqual(len(short["activities"]), 1)
        self.assertNotIn("name", short["activities"][0])
        log = dashboard(self.home, all_history=True)
        self.assertEqual(log["start_date"], start.astimezone(self.zone).date().isoformat())
        self.assertEqual([r["id"] for r in log["activities"]], [recent.record_id, early.record_id])
        self.assertEqual(log["activities"][0]["sport_label"], "越野跑")
        walk = log["activities"][1]
        self.assertEqual(walk["name"], "Morning hills")
        self.assertEqual((walk["sport"], walk["sport_label"]), ("other", "徒步"))
        self.assertEqual(walk["source_label"], "佳明中国区")
        self.assertEqual((walk["steps"], walk["avg_temperature_c"]), (6800, -2))
        self.assertIsNone(walk["pace_min_per_km"])
        self.assertNotIn("redacted", json.dumps(log))
        detail = session(self.home, early.record_id)
        self.assertEqual(detail["activity"]["sources"], ["garmin-cn"])
        self.assertNotIn("redacted", json.dumps(detail))

    def test_chart_shares_one_fit_read_and_retains_missing_and_negative_measurements(self):
        self.store = SQLiteRecordStore(self.file)
        for day in (4, 8, 12):
            self.add("activity", {"sport": "cycling", "duration_min": 25, "distance_m": 8000},
                     when=self.zero - timedelta(days=day))
        ride = self.add("activity", {
            "sport": "cycling", "distance_m": 8000, "duration_min": 24, "avg_cadence_rpm": 90,
            "laps": [
                {"duration_min": 6, "distance_m": 2000, "avg_hr": 122 + i, "avg_power_w": 140 + i,
                 "avg_temperature_c": -1, "elevation_loss_m": i, "max_hr": 163}
                for i in range(4)
            ],
        })
        windows = [
            {"offset_min": 0, "altitude_end_m": -13, "latitude": "redacted"},
            {"offset_min": 2, "heart_rate_bpm_median": 142,
             "speed_mps_from_elapsed": 5.5, "device": "redacted"},
        ]
        with patch("athlete_growth.interfaces.web.records.StoredFitContextReader.read",
                   return_value={"windows": windows, "windows_truncated": True}) as read:
            view = session(self.home, ride.record_id)
        read.assert_called_once()
        self.assertNotIn("redacted", json.dumps(view, allow_nan=False))
        self.assertEqual(view["windows"][0], {"offset_min": 0, "altitude_end_m": -13})
        self.assertEqual(view["windows"][1]["speed_km_per_hour"], 19.8)
        self.assertTrue(view["windows_truncated"])
        self.assertEqual(view["activity"]["avg_cadence_rpm"], 90)
        self.assertEqual(view["laps"][0]["avg_temperature_c"], -1)
        self.assertEqual(view["laps"][0]["max_hr"], 163)
        self.assertEqual(view["laps"][2]["comparison"]["heart_rate_delta_bpm"], 1)
        self.assertEqual(view["laps"][3]["elevation_loss_m"], 3)
        self.assertEqual(view["comparable"]["sample_count"], 3)
        self.assertEqual(view["comparable"]["median"], 19.2)
        self.assertEqual(view["halves"]["status"], "descriptive")
