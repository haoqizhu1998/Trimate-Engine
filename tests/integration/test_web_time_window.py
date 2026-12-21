"""Mixed-offset records must agree across the journal, reports and saved projections."""

from __future__ import annotations

import unittest
from contextlib import redirect_stdout
from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

from athlete_growth.adapters.storage import ProfileRegistry, SQLiteRecordStore, VaultLayout
from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.interfaces.cli import main as cli
from athlete_growth.interfaces.web.workbench import Workbench


class TimeWindowTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        home = Path(directory.name) / "synthetic"
        with redirect_stdout(StringIO()):
            self.assertEqual(cli.main([
                "init", "--name", "Synthetic", "--timezone", "Asia/Shanghai",
                "--data-home", str(home),
            ]), 0)
        owner = ProfileRegistry(home / "config.toml").default_profile_id()
        assert owner is not None
        self.owner = owner
        self.store = SQLiteRecordStore(VaultLayout(home, self.owner).database_file)
        self.web = Workbench(home)

    def activity(self, stamp, *, owner=None):
        record = CanonicalRecord.create(
            athlete_id=owner or self.owner, kind="activity", occurred_at=stamp,
            data={"sport": "running", "laps": [{"distance_m": n} for n in (100, 200, 300)]},
        )
        self.store.save(record)
        return record

    def call(self, name, **arguments):
        return self.web.run({"name": name, "arguments": arguments})

    def test_evening_check_in_belongs_to_local_day_and_week(self):
        step = self.call(
            "preview_check_in", occurred_at="2026-03-03T16:08:00+08:00",
            fatigue=3, soreness=1, pain=0, mood=7, motivation=8, illness=False,
        )
        ticket = self.web.run(step["next"])
        self.web.run({"token": ticket["token"], "consent": True})
        report = self.call("get_today_report", date="2026-03-03")["result"]
        self.assertEqual(report["subjective"]["mood"], 7)
        for day in ("2026-03-02", "2026-03-04"):
            self.assertIsNone(self.call("get_today_report", date=day)["result"]["subjective"])
        week = self.call("get_weekly_report", end_date="2026-03-03")["result"]
        self.assertEqual(week["objective"]["check_in_days"], 1)
        self.assertEqual(week["subjective"], report["subjective"])

    def test_microsecond_endpoints_current_and_historical_snapshots(self):
        start = datetime.fromisoformat("2026-03-03T00:00:00+08:00")
        tick = timedelta(microseconds=1)
        end = start + timedelta(days=1) - tick
        first = self.activity(start)
        same = self.activity(start.astimezone(UTC))
        last = self.activity(end)
        middle = self.activity((start + tick).astimezone(UTC))
        before = self.activity(start - tick)
        after = self.activity((end + tick).astimezone(UTC))
        foreign = self.activity(end, owner="other")
        ids = self.store.list_current_ids(self.owner) + (foreign.record_id,)
        records = sorted((first, same), key=lambda x: x.record_id) + [middle, last]
        self.assertEqual(self.store.list_current(self.owner), [before, *records, after])
        lo, hi = start.astimezone(UTC), end.astimezone(UTC)
        current = self.store.list_current(self.owner, kind="activity", start=lo, end=hi)
        self.assertEqual(current, records)
        self.assertEqual(self.store.list_current(self.owner, start=end, end=end), [last])
        self.store.retire(last.record_id)
        self.assertEqual(self.store.list_current(self.owner, start=lo, end=hi), records[:-1])
        self.assertEqual(self.store.list_by_ids(self.owner, ids, start=lo, end=hi), records)

    def test_dst_repeated_hour_sorted_by_instant_and_segment_pages_unchanged(self):
        zone = ZoneInfo("America/New_York")
        start = datetime(2026, 11, 1, 1, 30, tzinfo=zone)
        end = start.replace(fold=1)
        later = self.activity(end)
        earlier = self.activity(start)
        between = self.activity(datetime.fromisoformat("2026-11-01T01:05:00-05:00"))
        records = self.store.list_current(self.owner, start=start, end=end)
        self.assertEqual([r.record_id for r in records],
                         [earlier.record_id, between.record_id, later.record_id])
        listed = self.call("list_activities", limit=2, date="2026-11-01")["result"]
        self.assertEqual(listed["total_count"], 3)
        self.assertEqual([r["record_id"] for r in listed["activities"]],
                         [later.record_id, between.record_id])
        first = self.call("get_activity_segment_page", record_id=later.record_id, limit=2)["result"]
        second = self.call("get_activity_segment_page", record_id=later.record_id, limit=2,
                           offset=first["next_offset"])["result"]
        self.assertFalse(second["has_more"])
        self.assertEqual([s["index"] for s in first["segments"] + second["segments"]], [1, 2, 3])
