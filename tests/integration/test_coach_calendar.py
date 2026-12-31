"""Operate the public local endpoints on temporary profiles, never on a user vault."""

from __future__ import annotations

import json
import unittest
from datetime import UTC, datetime, timedelta
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from athlete_growth.adapters.storage import SQLiteRecordStore, VaultLayout
from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.interfaces.mcp.server import call_tool
from athlete_growth.interfaces.web.onboarding import Welcome
from athlete_growth.interfaces.web.server import LocalServer


class CoachCalendarTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())) / "private"
        self.app = Welcome(self.home, None).create(
            {
                "name": "Demo",
                "timezone": "UTC",
                "consent": True,
            }
        )
        self.server = self.enterContext(LocalServer(self.app))
        thread = Thread(target=self.server.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(self.server.shutdown)
        self.store = SQLiteRecordStore(VaultLayout(self.home, self.app.subject).database_file)
        self.now = datetime.now(UTC)
        self.today = self.now.date()
        self.add("check-in", 0, illness=False, pain=0, fatigue=2, soreness=2)
        for ago in range(1, 43):
            if ago % 7:
                self.add(
                    "activity",
                    ago,
                    sport="running",
                    duration_min=50,
                    distance_m=10000,
                    avg_hr=140,
                    rpe=4,
                )

    def add(self, kind, ago, **data):
        entry = CanonicalRecord.create(
            athlete_id=self.app.subject,
            kind=kind,
            occurred_at=self.now - timedelta(days=ago),
            data=data,
        )
        self.store.save(entry)
        return entry.record_id

    def request(self, body=None, expected=200, **headers):
        http = HTTPConnection("127.0.0.1", self.server.server_port, timeout=15)
        try:
            http.request(
                "POST" if body is not None else "GET",
                "/api/season",
                None if body is None else json.dumps(body),
                {
                    "X-Trimate-Session": self.app.access,
                    "Origin": self.server.origin,
                    "Content-Type": "application/json",
                    **headers,
                },
            )
            response = http.getresponse()
            result = json.loads(response.read())
            self.assertEqual(response.status, expected, str(result)[:250])
            return result
        finally:
            http.close()

    def save(self, view, **request):
        body = {"revision": view["revision"], **request}
        preview = self.request(body)
        self.assertIn("preview_hash", preview)
        self.assertEqual(self.request()["version"], view["version"])
        return self.request({**body, "confirm_hash": preview["preview_hash"]})

    def start(self, **options):
        first = self.request()
        settings = {
            **first["settings"],
            "weeks": 16,
            "mode": "build",
            "sports": ["running"],
            "days": list(range(7)),
            "quality_day": self.today.weekday(),
            "long_day": (self.today.weekday() + 4) % 7,
            **options,
        }
        return self.save(first, action="generate", settings=settings)

    def day(self, view, offset=0):
        return next(
            s
            for w in view["weeks"]
            for s in w["sessions"]
            if s["date"] == str(self.today + timedelta(days=offset))
        )

    def test_explicit_preview_stale_on_new_observation_and_no_legacy_overwrite(self):
        self.request(expected=401, **{"X-Trimate-Session": "wrong"})
        first = self.request()
        body = {"action": "generate", "settings": first["settings"], "revision": first["revision"]}
        self.request(body, expected=403, Origin="null")
        proposal = self.request(body)
        self.assertEqual(self.request()["weeks"], [])
        self.add("activity", 1, sport="swimming", distance_m=1000, duration_min=20)
        self.request({**body, "confirm_hash": proposal["preview_hash"]}, expected=409)
        view = self.start()
        self.assertEqual(view["version"], 1)
        self.assertEqual(len({s["date"] for w in view["weeks"] for s in w["sessions"]}), 112)
        self.assertEqual(view["initial"], view["weeks"])
        self.assertFalse(self.store.list_current(self.app.subject, kind="training-plan"))
        self.assertEqual(call_tool("get_season", {}, self.home)["revision"], view["revision"])

    def test_event_splits_never_override_an_ambitious_target(self):
        event = {
            "date": str(self.today + timedelta(days=107)),
            "name": "A",
            "role": "primary",
            "sport": "triathlon",
            "distance_km": 113,
            "target_min": 270,
            "prior_min": 330,
            "splits": {"cycling": 160, "swimming": 35, "t1": 4, "t2": 3, "running": 100},
        }
        view = self.start(mode="race", events=[event])
        self.assertEqual(view["analysis"]["events"][0]["gap_min"], 32)
        self.assertEqual(view["settings"]["events"][0]["target_min"], 270)
        self.assertIn("挑战", view["analysis"]["events"][0]["description"])
        event["splits"] = {"swimming": 35}
        forecast = self.request(
            dict(
                action="generate",
                revision=view["revision"],
                settings={**view["settings"], "events": [event]},
            )
        )
        splits = forecast["analysis"]["events"][0]["suggested_splits"]
        self.assertEqual(splits["swimming"], 35)
        self.assertAlmostEqual(sum(splits.values()), 270, places=2)

    def test_edit_locked_across_replan_and_stale_confirm(self):
        view = self.start()
        old = self.day(view, 2)
        body = dict(
            action="edit", revision=view["revision"], id=old["id"], patch={"title": "保留这一课"}
        )
        proposal = self.request(body)
        body["confirm_hash"] = proposal["preview_hash"]
        edited = self.request(body)
        self.request(body, expected=409)
        self.assertTrue(self.day(edited, 2)["locked"])
        rerun = self.save(edited, action="replan", week=1)
        self.assertEqual(self.day(rerun, 2)["title"], "保留这一课")
        self.assertEqual(view["initial"], rerun["initial"])

    def test_invalid_dates_foreign_activity_and_unconfirmed_edits_are_rejected(self):
        view = self.start()
        key = self.day(view)["id"]
        self.request(
            dict(action="edit", id=key, revision=view["revision"], patch={"date": "2100-12-01"}),
            400,
        )
        self.request(
            dict(
                action="feedback",
                id=key,
                revision=view["revision"],
                effort="hard",
                activity_id="unknown",
            ),
            400,
        )
        self.request(
            dict(action="edit", id=key, revision=view["revision"], patch={"locked": "false"}), 400
        )
        self.assertEqual(self.request()["revision"], view["revision"])

    def test_season_mcp_round_trip_paged_and_previews_never_write(self):
        first = call_tool("get_season", {}, self.home)
        request = dict(revision=first["revision"], action="generate", settings=first["settings"])
        page = call_tool("preview_season", dict(request=request, week=8), self.home)
        self.assertEqual(page["week_count"], 16)
        self.assertEqual([w["index"] for w in page["weeks"]], [8])
        confirmation = page["preview_hash"]
        with self.assertRaises(ValueError):
            call_tool(
                "preview_season", dict(request={**request, "confirm_hash": confirmation}), self.home
            )
        bad = {**request, "settings": {**request["settings"], "weeks": 15}}
        with self.assertRaises(ValueError):
            call_tool("confirm_season", dict(request=bad, preview_hash=confirmation), self.home)
        self.assertFalse(self.request()["weeks"])
        last = call_tool(
            "confirm_season", dict(request=request, preview_hash=confirmation, week=16), self.home
        )
        self.assertEqual(last["weeks"][0]["index"], 16)
        self.assertEqual(self.request()["revision"], last["revision"])
        with self.assertRaises(ValueError):
            call_tool("confirm_season", dict(request=request, preview_hash=confirmation), self.home)

    def test_minor_auto_ease_is_opt_in_and_undo_preserves_manual_edits(self):
        view = self.start(auto_ease=True)
        row = self.day(view)
        response = dict(action="feedback", id=row["id"], effort="hard", reason="fatigue")
        reduced = self.save(view, **response)
        change = reduced["changes"][0]
        self.assertTrue(change["undoable"])
        self.assertLess(change["after"]["duration_min"], change["before"]["duration_min"])
        self.assertEqual(self.request()["changes"], reduced["changes"])
        unchanged = self.save(reduced, **response)
        self.assertEqual(unchanged["changes"], reduced["changes"])
        edited = self.save(
            unchanged, action="edit", id=change["after"]["id"], patch={"title": "手工修改"}
        )
        self.assertFalse(edited["changes"][0]["undoable"])
        self.request(dict(revision=edited["revision"], action="undo", id=change["id"]), 400)

    def test_major_changes_need_second_confirmation_and_can_be_declined_or_reversed(self):
        start = self.start(auto_ease=True)
        response = dict(
            action="feedback", id=self.day(start)["id"], effort="stopped", reason="intensity"
        )
        proposal = self.save(start, **response)
        self.assertEqual(proposal["weeks"], start["weeks"])
        ignored = self.save(proposal, action="dismiss", id=proposal["suggestions"][0]["id"])
        self.assertFalse(ignored["suggestions"])
        again = self.save(ignored, **response)
        accepted = self.save(again, action="accept", id=again["suggestions"][0]["id"])
        self.assertNotEqual(start["weeks"], accepted["weeks"])
        restored = self.save(accepted, action="undo", id=accepted["changes"][0]["id"])
        self.assertEqual(start["weeks"], restored["weeks"])
        self.assertTrue(self.request()["changes"][0]["undone"])

    def test_partial_feedback_and_cross_day_match_are_not_imputed_or_reused(self):
        start = self.start()
        row = self.day(start)
        self.assertGreater(row["reps"], 1)
        extra = self.add("activity", 1, sport="running", duration_min=12, distance_m=1900)
        view = self.request()
        saved = self.save(
            view,
            action="feedback",
            id=row["id"],
            completed=row["reps"] - 1,
            reason="time",
            activity_id=extra,
        )
        self.assertEqual(saved["feedback"][0]["planned"], row["reps"])
        self.assertEqual(saved["feedback"][0]["activity_id"], extra)
        self.assertFalse(saved["suggestions"])
        self.assertEqual(start["weeks"], saved["weeks"])
        added = self.save(
            saved,
            action="add",
            patch=dict(
                date=str(self.today), sport="running", title="追加", detail="慢跑", distance_m=2000
            ),
        )
        key = next(s["id"] for s in added["weeks"][0]["sessions"] if s["title"] == "追加")
        self.request(
            dict(action="feedback", id=key, activity_id=extra, revision=added["revision"]), 400
        )
        self.assertEqual(self.request()["initial"], start["initial"])

    def test_pain_disables_training_changes_and_retains_evidence(self):
        view = self.start()
        blocked = self.save(view, action="feedback", id=self.day(view)["id"], reason="pain")
        self.assertTrue(blocked["blocked"])
        self.assertTrue(self.request()["blocked"])
        self.request(dict(action="review", revision=blocked["revision"]), 400)
        self.assertEqual(self.request()["weeks"], view["weeks"])

    def test_manual_reschedule_never_duplicates_the_original_id(self):
        view = self.start()
        row = self.day(view, 2)
        later = str(self.today + timedelta(days=9))
        edited = self.save(view, action="edit", id=row["id"], patch={"date": later})
        plan = self.save(edited, action="replan", week=1)
        matches = [s for w in plan["weeks"] for s in w["sessions"] if s["id"] == row["id"]]
        self.assertEqual([s["date"] for s in matches], [later])
        self.assertEqual(self.day(plan, 2)["kind"], "rest")

    def test_both_profile_and_new_evidence_checked_in_transaction(self):
        record = CanonicalRecord.create(
            athlete_id=self.app.subject, kind="season-plan", occurred_at=self.now, data={}
        )
        old = self.store.list_current_ids(self.app.subject)
        self.add("activity", 0, sport="running", duration_min=5)
        with self.assertRaises(ValueError):
            self.store.replace_singleton(
                self.app.subject, "season-plan", None, record, expected_projection=old
            )
        self.assertFalse(self.store.list_current(self.app.subject, kind="season-plan"))

    def test_review_keeps_todays_session_until_the_athlete_links_a_record(self):
        for_review = self.start()
        row = self.day(for_review)
        actual = self.add("activity", 0, sport="running", duration_min=15, distance_m=3000)
        refreshed = self.save(self.request(), action="review")
        self.assertEqual(self.day(refreshed), row)
        linked = self.save(
            refreshed, action="feedback", id=row["id"], completed=1, activity_id=actual
        )
        self.assertEqual(linked["feedback"][0]["activity_id"], actual)
        self.assertEqual(linked["initial"], for_review["initial"])

    def test_only_add_activity_does_not_erase_pain_or_partially_completed_reps(self):
        start = self.start()
        row = self.day(start)
        self.save(start, action="feedback", id=row["id"], reason="pain", completed=1, effort="hard")
        actual = self.add("activity", 0, sport="running", duration_min=15, distance_m=3000)
        linked = self.save(self.request(), action="feedback", id=row["id"], activity_id=actual)
        self.assertEqual(linked["feedback"][0]["reason"], "pain")
        self.assertEqual(linked["feedback"][0]["completed"], 1)
        self.assertEqual(linked["feedback"][0]["effort"], "hard")
        self.assertTrue(linked["blocked"])
        self.assertTrue(self.request()["blocked"])
        changed = self.save(linked, action="feedback", id=row["id"], reason="time")
        self.assertIn("疼痛", changed["message"])
        self.assertFalse(changed["blocked"])
        self.assertFalse(self.request()["blocked"])

    def test_volume_edit_retains_no_obsolete_interval_targets(self):
        saved = self.start()
        row = self.day(saved)
        req = dict(id=row["id"], action="edit", patch={"distance_m": 100, "duration_min": 5})
        self.request({**req, "revision": saved["revision"]}, 400)
        req["patch"]["detail"] = "仅做热身活动"
        updated = self.save(saved, **req)
        after = self.day(updated)
        for key in ("reps", "quality_min", "calibration", "repeat_m"):
            self.assertNotIn(key, after)
