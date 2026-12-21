"""Personal dashboard projections over temporary, synthetic private vaults only."""
from __future__ import annotations

import hashlib
import json
import unittest
import zipfile
from contextlib import redirect_stdout
from datetime import UTC, datetime, timedelta
from io import BytesIO, StringIO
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
from athlete_growth.adapters.storage.device_queries import SQLiteDeviceQueryWriter
from athlete_growth.application.calibration import SportCalibrationService
from athlete_growth.application.preferences import TrainingPreferenceService
from athlete_growth.domain.records import CanonicalRecord, EvidenceRef
from athlete_growth.interfaces.cli import main as cli
from athlete_growth.interfaces.host.tools import configure_automation
from athlete_growth.interfaces.web import personal
from athlete_growth.interfaces.web.personal import overview
from athlete_growth.interfaces.web.workbench import Workbench
from athlete_growth.ports.data_source import SyncBatch, SyncWindow


class PersonalOverviewTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.zone = ZoneInfo("Asia/Shanghai")
        self.now = datetime.now(UTC).replace(microsecond=0)
        with redirect_stdout(StringIO()):
            self.assertEqual(0, cli.main([
                "init", "--data-home", str(self.home), "--name", "Test runner",
                "--timezone", self.zone.key,
            ]))
        uid = ProfileRegistry(self.home / "config.toml").default_profile_id()
        assert uid
        self.owner = uid
        self.layout = VaultLayout(self.home, self.owner)
        self.store = SQLiteRecordStore(self.layout.database_file)

    def add(self, kind, data, ago=0, source=None, raw=None, owner=None):
        stamp = self.now - timedelta(days=ago)
        refs = (EvidenceRef(source, "secret-source-id", stamp, raw),) if source else ()
        record = CanonicalRecord.create(
            athlete_id=owner or self.owner, kind=kind, data=data, occurred_at=stamp, evidence=refs,
        )
        self.assertTrue(self.store.save(record))
        return record

    def overview(self):
        db = self.layout.database_file
        before = (db.stat().st_mtime_ns, db.stat().st_mode)
        result = overview(self.home)
        self.assertEqual(before, (db.stat().st_mtime_ns, db.stat().st_mode))
        payload = json.dumps(result, allow_nan=False)
        for value in [self.owner, str(self.home), "private-field", "secret-source-id", "986548272"]:
            self.assertNotIn(value, payload)
        self.assertEqual(sum(r["count"] for r in result["inventory"]), result["total"])
        self.assertEqual(result["total"] + result["retired_total"], result["archive_total"])
        return result

    def test_first_visit_neither_migrates_nor_claims_device_authorization(self):
        self.layout.database_file.chmod(0o400)
        doc = self.overview()
        self.assertEqual(doc["profile"]["display_name"], "Test runner")
        self.assertEqual(doc["profile"]["timezone"], self.zone.key)
        self.assertEqual(doc["total"], 0)
        self.assertEqual(doc["preferences"]["source"], "none")
        self.assertEqual(len(doc["devices"]), 7)
        for item in doc["devices"]:
            self.assertIsNone(item["last_run"])
            self.assertIsNone(item["last_query"])
            self.assertIsNone(item["policy"])
        self.assertEqual([c["status"] for c in doc["calibrations"]], ["missing"] * 3)
        self.assertEqual(doc["growth"]["outcome_count"], 0)

    def test_preferences_history_notes_and_outside_tool_window(self):
        service = TrainingPreferenceService(self.owner, self.store)
        for changes in [
            {"focus_sport": "running", "aerobic_mixing": False},
            {"preferred_long_weekday": 0},
        ]:
            service.confirm(changes, str(service.preview(changes)["preview_hash"]))
        self.add("context-event", {"memory_type": "preference", "note": "choice"}, ago=801)
        for i in range(57):
            self.add("context-event", {"memory_type": "goal_note", "note": str(i)}, ago=i+1)
        self.add("context-event", {"memory_type": "other", "note": "private-field"})
        self.add("activity", {"origin": "manual", "duration_min": 32, "sport": "running"})
        self.add("body_status", {"origin": "manual", "fatigue": 0, "illness": False})
        self.add("context-event", {"memory_type": "goal_note", "note": "private-field"},
                 owner="different")
        doc = self.overview()
        self.assertEqual(doc["preferences"]["preferences"], {
            "focus_sport": "running", "aerobic_mixing": False, "preferred_long_weekday": 0,
        })
        self.assertEqual([p["current"] for p in doc["preference_history"]], [True, False])
        self.assertEqual(len(doc["memory"]), 60)
        self.assertEqual(doc["memory"][-1]["fields"], {"note": "choice"})
        self.assertEqual(doc["retired_total"], 1)
        self.assertEqual(doc["total"], 62)

    def test_inventory_distinct_sources_retired_versions_and_local_day(self):
        doc = self.add("hrv", {"last_night_avg_ms": 43}, ago=501, source="garmin-cn")
        self.store.retire(doc.record_id)
        self.add("hrv", {"last_night_avg_ms": 50, "calendar_date": "2021-01-01"},
                 ago=200, source="apple-health")
        stamp = datetime(2021, 1, 1, 17, tzinfo=UTC)
        shared = CanonicalRecord.create(
            athlete_id=self.owner, kind="hrv", data={"last_night_avg_ms": 57}, occurred_at=stamp,
            evidence=tuple(EvidenceRef(source, str(i), stamp) for i, source in enumerate(
                ("garmin-cn", "garmin-cn", "apple-health")
            )),
        )
        self.store.save(shared)
        self.add("plan-execution:private-field:session", {"status": "completed"})
        self.add("plan-execution:private-field:session-2", {"status": "partial"})
        report = self.overview()
        catalog = {i["kind"]: i for i in report["inventory"]}
        self.assertEqual(catalog["plan-execution"]["count"], 2)
        hrv = catalog["hrv"]
        self.assertEqual((hrv["first"], hrv["last"], hrv["count"]),
                         ("2021-01-01", "2021-01-02", 2))
        self.assertEqual({i["source"]: i["count"] for i in hrv["sources"]},
                         {"garmin-cn": 1, "apple-health": 2})

    def test_real_fit_header_product_aggregated_and_json_fallback_verified(self):
        # Synthetic file_id message with manufacturer Garmin, product 4315 and a dummy serial.
        packet = bytes.fromhex(
            "0c2000001c0000002e46495440000000000400010001028402028403048c00040100db1011111111948b"
        )
        buffer = BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("private-field.fit", packet)
        payload = buffer.getvalue()
        digest = hashlib.sha256(payload).hexdigest()
        folder = self.layout.raw / "garmin-cn"
        path = folder / "assets" / digest[:2] / f"{digest}.zip"
        path.parent.mkdir(parents=True)
        path.write_bytes(payload)
        self.add("activity", {
            "device_id": 986548272, "original_fit_zip_sha256": digest, "detail_status": "complete",
        }, ago=4, source="garmin-cn")
        self.add("activity", {"device_id": 986548272, "detail_status": "partial"},
                 ago=3, source="garmin-cn")
        raw = json.dumps({"_activity_sections": {
            "activity": {"metadataDTO": {"deviceModel": "Example 01"}},
            "details": {"secret": "private-field"},
        }}).encode()
        key = hashlib.sha256(raw).hexdigest()
        doc = folder / key[:2] / f"{key}.json"
        doc.parent.mkdir(parents=True)
        doc.write_bytes(raw)
        self.add("activity", {"device_id": "private-field"}, source="garmin-cn", raw=key)
        report = self.overview()
        item = report["devices"][0]
        self.assertEqual(item["models"], ["Example 01", "Forerunner 965"])
        self.assertEqual(item["coverage"], {"complete": 1, "partial": 1, "summary_only": 1})
        self.assertEqual([(r["alias"], r["activities"]) for r in item["hardware"]],
                         [("设备 A", 2), ("设备 B", 1)])
        doc.write_bytes(b'{"deviceName": "not real"}')
        path.write_bytes(b"damaged")
        self.assertEqual(self.overview()["devices"][0]["models"], [])

    def test_no_write_runtime_or_whole_archive_decoding_when_product_is_unknown(self):
        # A legacy recorder has no model in either canonical records or raw metadata.
        for i in range(25):
            raw = json.dumps({"activityId": i, "private": "private-field"}).encode()
            digest = hashlib.sha256(raw).hexdigest()
            file = self.layout.raw / "garmin-cn" / digest[:2] / f"{digest}.json"
            file.parent.mkdir(exist_ok=True, parents=True)
            file.write_bytes(raw)
            self.add("activity", {"device_id": 986548272}, ago=i, source="garmin-cn", raw=digest)
        with (
            patch("athlete_growth.interfaces.host.tools.HostRuntime.load",
                  side_effect=AssertionError("must not initialize write-capable stores")),
            patch.object(personal, "_json_model", wraps=personal._json_model) as decoded,
        ):
            first = self.overview()["devices"][0]
            self.assertEqual(first["activities"], 25)
            self.assertEqual(first["models"], [])
            self.assertLessEqual(decoded.call_count, 4)
            self.assertGreater(decoded.call_count, 0)
            decoded.reset_mock()
            self.assertEqual(self.overview()["devices"][0], first)
            decoded.assert_not_called()

    def test_policy_success_and_failure_are_distinct_from_manual_query(self):
        configure_automation(self.home, source="garmin-cn", interval_minutes=30)
        automation = SQLiteAutomationRepository(self.layout.database_file)
        policy = automation.get_subscription(self.owner, "garmin-cn")
        assert policy
        for ago in (2, 1):
            when = self.now - timedelta(days=ago)
            run = automation.start_sync_run(policy, now=when, reason="force")
            if ago == 2:
                automation.complete_sync_run(run.run_id, completed_at=when)
            else:
                automation.fail_sync_run(run.run_id, error="private-field", completed_at=when)
        writer = SQLiteDeviceQueryWriter(
            athlete_id=self.owner, store=self.store, raw_dir=self.layout.raw,
            timezone_name=self.zone.key,
        )
        window = SyncWindow(self.now.date(), self.now.date())
        writer.persist(SyncBatch(()), source="zepp", window=window, at=self.now)
        writer.record_failure(source="zepp", window=window, at=self.now + timedelta(minutes=1))
        devices = {d["source"]: d for d in self.overview()["devices"]}
        garmin = devices["garmin-cn"]
        self.assertEqual(garmin["policy"]["interval_minutes"], 30)
        self.assertIsNone(garmin["last_query"])
        self.assertEqual(garmin["last_run"]["error_type"], "UnknownError")
        self.assertEqual(garmin["last_success_at"],
                         (self.now - timedelta(days=2)).astimezone(self.zone).isoformat())
        self.assertEqual(devices["zepp"]["last_query"]["status"], "unavailable_or_invalid")
        self.assertEqual(devices["zepp"]["last_success_at"],
                         self.now.astimezone(self.zone).isoformat())
        self.assertIsNone(devices["zepp"]["policy"])

    def test_calibration_age_growth_and_full_active_goals(self):
        calibration = SportCalibrationService(self.owner, self.store)
        for sport, value, ago, test in (
            ("running", 5, 1, "field_test"), ("cycling", 240, 121, "lab_test"),
            ("swimming", 1.8, 7, "user_estimate"),
        ):
            day = self.now.date() - timedelta(days=ago)
            proof = calibration.preview(sport, value, day, test)
            calibration.confirm(sport, value, day, test, str(proof["preview_hash"]))
        for i in range(14):
            self.add("goal", {"title": f"Goal {i}", "goal_id": str(i)})
        self.add("goal", {"title": "private-field", "status": "retired"})
        work = Workbench(self.home)

        def save(step):
            pending = work.run(step)
            return work.run({"token": pending["token"], "consent": True})["result"]

        choice = work.run({"name": "preview_training_decision", "arguments": {}})["next"]
        choice["arguments"]["selected_option"] = "easy"
        saved = save(choice)
        save({"name": "record_decision_outcome", "arguments": {
            "decision_id": saved["decision_id"], "expected_revision": 0, "completed": True,
            "effect": "same", "pain_after": 0,
        }})
        doc = self.overview()
        self.assertEqual([r["status"] for r in doc["calibrations"]],
                         ["current", "stale", "unverified"])
        self.assertIsNone(doc["calibrations"][1]["reference_bands"])
        self.assertEqual(len(doc["growth"]["confirmed_goals"]), 14)
        self.assertEqual(doc["growth"]["completed_count"], 1)
