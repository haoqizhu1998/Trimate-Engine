"""Synthetic dual-watch ingestion, historical snapshots, feedback and comparison guards."""

from __future__ import annotations

import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

from athlete_growth.adapters.garmin_cn.connector import (
    activity_detail_coverage,
    known_activity_summaries,
)
from athlete_growth.adapters.storage import SQLiteRecordStore
from athlete_growth.application.activity_links import resolve_activity_ids
from athlete_growth.application.ingest import IngestionService
from athlete_growth.application.performance import EndurancePerformanceService, current_activities
from athlete_growth.application.plan.execution import PlanExecutionService
from athlete_growth.application.report.training_week import summarize_training_week
from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.ports.data_source import RawSourceRecord, SyncBatch

NOW = datetime(2026, 3, 16, 12, tzinfo=UTC)
AT = NOW - timedelta(days=1)


def raw(source, at=AT, sid="same-number", **data):
    return RawSourceRecord(
        source=source, kind="activity", source_id=sid, occurred_at=at,
        payload={"sport": "running", "duration_min": 50, "distance_m": 10000, **data},
    )


class RecordingProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.store = SQLiteRecordStore(self.root / "test.sqlite3")
        self.service = EndurancePerformanceService("demo", self.store, now=NOW)

    def ingest(self, *rows, owner="demo"):
        return IngestionService(
            athlete_id=owner, store=self.store, raw_dir=self.root / owner / "raw",
        ).ingest(SyncBatch(tuple(rows)))

    def current(self):
        return current_activities(
            self.store, "demo", start=NOW - timedelta(days=42), end=NOW,
        )

    def row(self):
        return self.service.get_training_load_context(sport="running")["sports"][0]

    def test_raw_versions_replay_and_source_specific_device_points(self):
        a = raw("garmin-cn", training_load=80, rpe=4, role="private-marker")
        b = raw("coros", at=AT + timedelta(seconds=10), duration_min=50.3,
                distance_m=10100, training_load=112)
        first = self.ingest(b, a)
        self.assertEqual((first.inserted, first.duplicates), (1, 1))
        watermark = self.store.list_current_ids("demo")
        self.assertEqual(len(watermark), 2)
        self.assertEqual(len(self.current()), 1)
        self.assertEqual(len(list((self.root / "demo" / "raw").rglob("*.json"))), 2)
        session = self.current()[0]
        detail = self.service.get_activity_detail(session.record_id)
        self.assertEqual(detail["source_count"], 2)
        self.assertEqual(
            [(d["source"], d["training_load"]) for d in detail["device_loads"]],
            [("garmin-cn", 80), ("coros", 112)],
        )
        row = self.row()
        self.assertEqual(row["load_7d"], 80)
        self.assertEqual(row["independent_load"]["total_7d"], 200)
        self.assertEqual(row["external_volume"]["distance_m"]["total_7d"], 10000)
        self.assertEqual(row["load_evidence"][0]["device_loads"], detail["device_loads"])
        self.assertNotIn("private-marker", str(row))
        self.assertNotIn("same-number", str(row))
        progress = self.service.get_sport_progress_context()["sports"][0]
        self.assertEqual(progress["weeks"][-1]["sessions"], 1)
        self.assertEqual(progress["weeks"][-1]["duration_min"], 50)
        self.assertEqual(progress["weeks"][-1]["sources"], ["coros", "garmin-cn"])
        replay = self.ingest(a, b)
        self.assertEqual((replay.inserted, replay.duplicates, replay.raw_files), (0, 2, 0))
        self.assertFalse(replay.has_changes)
        self.assertEqual(self.row(), row)
        self.assertEqual(self.store.list_current_ids("demo"), watermark)
        self.ingest(a, b, owner="other")
        self.assertEqual(len(self.store.list_current("other")), 1)
        self.assertEqual(self.row(), row)
        corrected = self.ingest(raw("coros", at=AT + timedelta(hours=2), training_load=112))
        self.assertEqual(corrected.updated, 1)
        self.assertEqual(len(self.current()), 2)
        self.assertEqual(len(self.store.list_by_ids("demo", watermark)), 1)
        self.assertEqual(self.row()["external_volume"]["distance_m"]["total_7d"], 20000)
        self.assertIsNone(self.row()["independent_load"]["total_7d"])
        self.assertEqual(self.ingest(b).updated, 1)
        self.assertEqual(len(self.current()), 1)

    def test_latest_device_can_follow_secondary_scores_without_adding_sources(self):
        self.ingest(
            raw("garmin-cn", at=AT - timedelta(days=1), training_load=65),
            raw("coros", at=AT - timedelta(days=1, seconds=-2), training_load=110),
            raw("coros", sid="next", training_load=80),
        )
        row = self.row()
        self.assertEqual((row["load_method"], row["load_7d"]), ("coros:training_load", 190))
        self.assertEqual(row["load_7d_sessions"], 2)
        self.assertIsNone(row["independent_load"]["total_7d"])
        self.assertEqual(row["external_volume"]["duration_min"]["total_7d"], 100)
        self.assertEqual(row["external_volume"]["distance_m"]["total_7d"], 20000)

    def test_same_time_is_insufficient_for_ambiguous_or_conflicting_sources(self):
        cases = (
            (raw("garmin-cn"), raw("coros", sport="cycling")),
            (raw("garmin-cn"), raw("garmin-cn", sid="other")),
            (raw("garmin-cn"), raw("coros", distance_m=10500)),
            (raw("garmin-cn"), raw("coros", distance_m=None)),
            (raw("garmin-cn"), raw("coros", distance_m=True)),
            (raw("garmin-cn"), raw("coros", at=AT + timedelta(minutes=50))),
            (raw("garmin-cn", sport="triathlon"), raw("coros", sport="triathlon", leg="run")),
            (raw("garmin-cn", leg_index=1), raw("coros", leg_index=2)),
            (raw("garmin-cn"), raw("coros"), raw("coros", sid="other")),
            (raw("garmin-cn"), raw("coros", at=AT + timedelta(seconds=10)),
             raw("suunto", at=AT + timedelta(seconds=20))),
            (raw("garmin-cn", duration_min=0.1),
             raw("coros", duration_min=0.1, at=AT + timedelta(seconds=6))),
        )
        for index, rows in enumerate(cases):
            with self.subTest(index=index):
                owner = f"subject{index}"
                self.ingest(*rows, owner=owner)
                self.assertEqual(len(self.store.list_current(owner)), len(rows))

    def test_midnight_boundary_counts_once_and_future_scores_are_not_backfilled(self):
        midnight = datetime(2026, 3, 12, tzinfo=ZoneInfo("Asia/Shanghai"))
        a = raw("garmin-cn", at=midnight - timedelta(seconds=4), training_load=30)
        b = raw("coros", at=midnight + timedelta(seconds=2), rpe=4, training_load=51)
        self.ingest(b)
        self.assertTrue(self.ingest(a).has_changes)
        local = EndurancePerformanceService(
            "demo", self.store, now=NOW, timezone_name="Asia/Shanghai",
        )
        past = local.get_training_load_context(end_date=date(2026, 3, 11))["sports"][0]
        self.assertEqual(past["sessions_7d"], 1)
        self.assertIsNone(past["independent_load"]["total_7d"])
        self.assertEqual(len(past["load_evidence"][0]["device_loads"]), 1)
        self.assertEqual(self.store.list_current("demo", start=midnight, end=NOW), [])
        latest = local.get_training_load_context()["sports"][0]
        self.assertEqual(len(latest["load_evidence"][0]["device_loads"]), 2)
        self.assertEqual(latest["independent_load"]["total_7d"], 200)

    def test_dst_prior_week_minutes_and_historical_end_date(self):
        zone = ZoneInfo("America/New_York")
        local = EndurancePerformanceService("demo", self.store, now=NOW, timezone_name=zone.key)
        # The spring transition makes the prior seven local dates shorter than 168 hours.
        for day, score in (("2026-02-16", 10), ("2026-02-23", 20),
                           ("2026-03-01", 30), ("2026-03-09", 40), ("2026-03-16", 900)):
            stamp = datetime.fromisoformat(day).replace(tzinfo=zone)
            if day == "2026-03-01":
                stamp += timedelta(hours=23, minutes=59)
            self.ingest(raw("garmin-cn", at=stamp, sid=day, training_load=score,
                            duration_min=score, rpe=1))
        past = local.get_training_load_context(end_date=date(2026, 3, 15))["sports"][0]
        self.assertIsNone(past["load_ratio"])
        self.assertIsNone(past["independent_load"]["previous_3_week_mean"])
        self.ingest(raw("garmin-cn", at=datetime(2026, 3, 2, tzinfo=zone),
                        sid="midnight", training_load=20, duration_min=20, rpe=1))
        row = local.get_training_load_context(end_date=date(2026, 3, 15))["sports"][0]
        self.assertEqual(row["load_7d"], 40)
        self.assertEqual(row["load_ratio"], 1.5)
        self.assertEqual(row["independent_load"]["weekly_totals_latest_first"], [40, 20, 50, 10])
        self.assertEqual(row["independent_load"]["change_percent"], 50)

    def test_confirmed_execution_follows_old_primary_after_late_dual_recording(self):
        self.ingest(raw("coros", training_load=53))
        original = self.current()[0].record_id
        plan = CanonicalRecord.create(
            athlete_id="demo", kind="training-plan", occurred_at=AT - timedelta(days=1),
            data={"plan_id": "plan", "start_date": str(AT.date()), "sessions": [
                {"session_id": s, "session_date": str(AT.date()), "sport": "running"}
                for s in ("s1", "s2")
            ]},
        )
        self.store.save(plan)
        service = PlanExecutionService("demo", self.store, timezone_name="UTC", now=NOW)
        args = dict(plan_id="plan", session_id="s1", activity_id=original,
                    status="completed", reason=None, pain_after=0, rpe=4)
        draft = service.preview(**args)
        service.confirm(**args, preview_hash=draft["preview_hash"])
        self.ingest(raw("garmin-cn", at=AT - timedelta(seconds=3), training_load=77, rpe=7))
        primary = self.current()[0].record_id
        self.assertNotEqual(original, primary)
        self.assertEqual(
            resolve_activity_ids(self.store, "demo", [original], self.current()),
            {original: primary},
        )
        self.assertEqual(self.row()["independent_load"]["total_7d"], 200)
        self.assertEqual(service.list("plan")["pending_reviews"][0]["activity_candidates"], [])
        with self.assertRaisesRegex(ValueError, "already linked"):
            service.preview(**{**args, "session_id": "s2", "activity_id": primary})
        week = summarize_training_week(
            "demo", self.store, end_date=NOW.date(), timezone_name="UTC", plan=plan, now=NOW,
        )
        self.assertEqual(week["workouts"][0]["plan_link_status"], "athlete_confirmed")
        self.assertEqual(week["plan_execution"]["linked_activity_count"], 1)
        self.ingest(raw("coros", at=AT + timedelta(hours=1), training_load=55))
        self.assertEqual(len(self.current()), 2)
        self.assertEqual(self.row()["independent_load"]["total_7d"], 550)

    def test_garmin_cache_never_borrows_another_watch_summary(self):
        self.ingest(
            raw("garmin-cn", sid="cn", detail_status="complete", garmin_summary_sha256="a"*64),
            raw("garmin-global", sid="global", detail_status="complete",
                garmin_summary_sha256="b"*64),
        )
        rows = self.current()
        self.assertEqual(known_activity_summaries(rows), {"cn": "a"*64})
        self.assertEqual(
            known_activity_summaries(rows, source="garmin-global"), {"global": "b"*64},
        )
        self.ingest(raw("garmin-global", sid="global", detail_status="partial"))
        self.assertEqual(known_activity_summaries(self.current(), source="garmin-global"), {})
        coverage = activity_detail_coverage(self.current(), source="garmin-global")
        self.assertEqual(coverage["partial"], 1)
