"""Observation coverage without a one-year ceiling or mixed HRV definitions."""
from __future__ import annotations

import json
import unittest
from contextlib import redirect_stdout
from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from athlete_growth.adapters.storage import ProfileRegistry, SQLiteRecordStore, VaultLayout
from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.interfaces.cli import main as cli
from athlete_growth.interfaces.web.wellness import observations


class ObservationTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())) / "Synthetic"
        with redirect_stdout(StringIO()):
            self.assertEqual(cli.main([
                "init", "--name", "Test", "--timezone", "Asia/Shanghai",
                "--data-home", str(self.home),
            ]), 0)
        self.uid = ProfileRegistry(self.home / "config.toml").default_profile_id()
        self.db = SQLiteRecordStore(VaultLayout(self.home, self.uid).database_file)
        self.start = datetime(2022, 1, 1, 16, tzinfo=UTC)

    def save(self, kind, data, offset=0, owner=None):
        self.db.save(CanonicalRecord.create(
            athlete_id=owner or self.uid, kind=kind, data=data,
            occurred_at=self.start + timedelta(days=offset),
        ))

    def test_full_range_and_normalization(self):
        self.save("daily-summary", {"steps": 0, "sleep_seconds": 22000, "body_battery": 0})
        self.save("steps", {"steps": 1024, "private_id": "never-show"})
        self.save("sleep", {"calendar_date": "2022-01-02", "sleep_seconds": 25200})
        self.save("body-weight", {"weight_kg": 60}, 450)
        self.save("steps", {"steps": 12344}, owner="another")
        self.save("stress", {"average_stress": 30}, 9999)
        result = observations(self.home)
        self.assertEqual(len(result["days"]), 2)
        row = result["days"][-1]
        self.assertEqual(row["day"], "2022-01-02")
        self.assertEqual(row["values"], {"steps": 1024, "sleep_minutes": 420, "body_battery": 0})
        self.assertEqual(row["origin"]["steps"], "steps")
        self.assertNotIn("never-show", json.dumps(result))

    def test_hrv_windows_and_checkin_are_not_guessed(self):
        self.assertEqual(observations(self.home)["days"], [])
        self.save("hrv", {"hrv": 53, "weekly_avg_ms": 52})
        self.save("hrv", {"hrv": 53, "last_night_avg_ms": 54}, 1)
        self.save("check-in", {"illness": False, "pain": 0, "context": {"work_stress": 3}})
        result = observations(self.home)
        self.assertEqual(result["days"][0]["values"], {"last_night_avg_ms": 54})
        self.assertEqual(result["days"][1]["values"], {"hrv": 53, "weekly_avg_ms": 52})
        self.assertEqual(result["checkins"][0]["values"],
                         {"illness": False, "pain": 0, "work_stress": 3})
