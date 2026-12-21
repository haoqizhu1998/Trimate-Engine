"""Recovery, goals and schedule read models over an isolated test profile."""
from __future__ import annotations

import json
import unittest
from contextlib import redirect_stdout
from datetime import UTC, datetime, time, timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

from athlete_growth.adapters.storage import ProfileRegistry, SQLiteRecordStore, VaultLayout
from athlete_growth.domain.records import CanonicalRecord, EvidenceRef
from athlete_growth.interfaces.cli import main as cli
from athlete_growth.interfaces.web.progress import overview


class WebProgressTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        zone = ZoneInfo("Asia/Shanghai")
        self.today = datetime.now(zone).date()
        self.zero = datetime.combine(self.today, time.min, zone).astimezone(UTC)
        with redirect_stdout(StringIO()):
            self.assertEqual(cli.main([
                "init", "--name", "Test", "--timezone", zone.key,
                "--data-home", str(self.home),
            ]), 0)
        self.owner = ProfileRegistry(self.home / "config.toml").default_profile_id()
        self.db = VaultLayout(self.home, self.owner).database_file
        self.store = SQLiteRecordStore(self.db)

    def add(self, kind, data, ago=0, source="A", owner=None, flags=()):
        stamp = self.zero - timedelta(days=ago)
        record = CanonicalRecord.create(
            athlete_id=owner or self.owner, kind=kind, data=data, occurred_at=stamp,
            evidence=(EvidenceRef(source, "hidden-source", stamp),), quality_flags=flags,
        )
        self.store.save(record)
        return record

    def test_empty_database_is_unchanged_and_missing_never_means_zero(self):
        self.db.chmod(0o400)
        before = self.db.stat().st_mtime_ns
        state = overview(self.home)
        self.assertEqual(len(state["days"]), 90)
        self.assertEqual(state["days"][0]["date"], (self.today - timedelta(days=89)).isoformat())
        self.assertEqual(state["days"][-1], {
            "date": self.today.isoformat(), "sleep_min": None, "resting_hr": None,
            "hrv_ms": None, "load_7d": None,
        })
        self.assertEqual((state["goals"], state["sessions"]), ([], []))
        self.assertEqual(self.db.stat().st_mtime_ns, before)
        self.assertEqual(self.db.stat().st_mode & 0o777, 0o400)

    def test_daily_series_respects_night_assignment_sources_and_gaps(self):
        self.add("daily-summary", {"sleep_seconds": 3600, "resting_hr": 52, "notes": "hidden"})
        self.add("sleep", {"calendar_date": self.today.isoformat(), "sleep_seconds": 27900}, 1)
        self.add("hrv", {"last_night_avg_ms": 61})
        self.add("hrv", {"last_night_avg_ms": 42}, 1, "B")
        self.add("hrv", {"last_night_avg_ms": 43}, 2, flags=("bad",))
        self.add("hrv", {"hrv": 59}, 3)
        self.add("hrv", {"last_night_avg_ms": 60}, 4)
        self.add("hrv", {"last_night_avg_ms": 70}, 5)
        self.add("daily-summary", {"resting_hr": 79}, 1, owner="other")
        self.add("activity", {"training_load": 15}, 6)
        self.add("activity", {"training_load": 50}, 7, "B")
        self.add("activity", {"training_load": 30})
        state = overview(self.home)
        days = state["days"]
        self.assertEqual(days[-1], {
            "date": self.today.isoformat(), "sleep_min": 465, "resting_hr": 52,
            "hrv_ms": 61, "load_7d": 45,
        })
        self.assertIsNone(days[-2]["sleep_min"])
        self.assertIsNone(days[-2]["resting_hr"])
        self.assertIsNone(days[-2]["load_7d"])
        self.assertEqual([day["hrv_ms"] for day in days[-4:-1]], [None, None, None])
        self.assertEqual(state["hrv"]["recent_7d_nights"], 3)
        self.assertIsNone(state["hrv"]["prior_21d_mean_ms"])
        self.assertNotIn("hidden", json.dumps(state, allow_nan=False))

    def test_active_goals_and_only_latest_approved_plan_with_user_confirmations(self):
        self.add("goal", {"goal_id": "race", "title": "10K", "priority": 1,
                          "deadline": self.today.isoformat(), "source_idea": "hidden"})
        self.add("goal", {"goal_id": "retired", "title": "hidden", "status": "retired"})
        for version, status in ((1, "approved"), (2, "approved"), (3, "draft")):
            self.add("training-plan", {
                "goal_id": "race", "plan_id": str(version), "version": version, "status": status,
                "sessions": [
                    {"session_id": session, "session_date": self.today.isoformat(), "sport": "run",
                     "duration_min": 10 * version, "session_order": order, "objective": "hidden"}
                    for order, session in [(2, "two"), (1, "one")]
                ],
            })
        self.add("plan-execution:2:one", {
            "plan_id": "2", "session_id": "one", "status": "partial",
            "rpe": 5, "pain_after": 0, "reason": "hidden",
        })
        self.add("activity", {"sport": "run", "duration_min": 20})
        state = overview(self.home)
        self.assertEqual([g["title"] for g in state["goals"]], ["10K"])
        self.assertEqual(state["goals"][0]["days_left"], 0)
        first, second = state["sessions"]
        self.assertEqual(first["duration_min"], 20)
        self.assertEqual(first["status"], "partial")
        self.assertEqual((first["rpe"], first["pain_after"]), (5, 0))
        self.assertNotIn("status", second)
        for private in ("hidden", self.owner):
            self.assertNotIn(private, json.dumps(state, allow_nan=False))

    def test_consistent_hrv_source_on_overlap_and_signed_targets(self):
        self.add("hrv", {"last_night_avg_ms": 42}, 2, "B")
        self.add("hrv", {"last_night_avg_ms": 44}, 1, "B")
        self.add("hrv", {"last_night_avg_ms": 62}, 1)
        self.add("hrv", {"last_night_avg_ms": 61})
        self.add("daily-summary", {"sleep_hours": 7.5})
        self.add("sleep", {"sleep_seconds": True})
        self.add("goal", {"goal_id": "change", "title": "Test", "target_metric": "delta",
                          "target_value": -1.5})
        state = overview(self.home)
        self.assertEqual([r["hrv_ms"] for r in state["days"][-3:]], [None, 62, 61])
        self.assertEqual(state["days"][-1]["sleep_min"], 450)
        self.assertEqual(state["goals"][0]["target_value"], -1.5)
