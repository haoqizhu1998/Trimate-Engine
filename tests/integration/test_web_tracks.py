"""Synthetic Garmin sync batches through the real ingestion and Web projection."""

from __future__ import annotations

import hashlib
import io
import json
import unittest
import zipfile
from contextlib import redirect_stdout
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from athlete_growth.adapters.garmin_cn.connector import GarminCnConnector
from athlete_growth.adapters.storage import ProfileRegistry, SQLiteRecordStore, VaultLayout
from athlete_growth.application.ingest.service import IngestionService
from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.domain.sports import normalize_sport
from athlete_growth.interfaces.cli import main as cli
from athlete_growth.interfaces.web import records, route_peers, tracks
from athlete_growth.ports.data_source import SyncBatch

START = datetime(2023, 12, 31, 16, 30, tzinfo=UTC)
# A synthetic FIT file. Five record messages, timer stop after the second record,
# timer start before the fourth. Real signed semicircles, timestamps and file CRC.
FIT = bytes.fromhex(
    "0c2000006d0000002e464954400000140003fd0486000485010485410000150003fd0486000100010100"
    "0000ca9a3b000000108ee338ee0001ca9a3b00000010e5de38ee0102ca9a3b00010003ca9a3b00000010"
    "3cda38ee0104ca9a3b00000005ca9a3b0000001093d538ee0006ca9a3b00000010ead038ee74cc"
)


def activity(number, samples, *, sport="trail_running", start=START, original=None):
    details = {
        "metricDescriptors": [
            {"key": "directLatitude", "metricsIndex": 2},
            {"key": "directTimestamp", "metricsIndex": 0},
            {"key": "directLongitude", "metricsIndex": 1},
        ],
        "activityDetailMetrics": [
            {"metrics": [int(start.timestamp() * 1000) + sec * 1000, x, y]}
            for sec, x, y in samples
        ],
    }
    return GarminCnConnector._to_raw({
        "kind": "activity", "source_id": str(number), "occurred_at": start.isoformat(),
        "payload": {
            "activityId": number, "activityName": "filtered", "deviceId": "filtered",
            "activityType": {"typeKey": sport}, "duration": 900, "distance": 2100.5,
            "_activity_sections": {"details": details},
            "_sync": {"original_fit_zip_sha256": (
                hashlib.sha256(original).hexdigest() if original else None
            )},
        },
        "original_file": original,
    })


class TrackIndexTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / "vault #1"
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main([
                "init", "--name", "Test", "--timezone", "Asia/Shanghai",
                "--data-home", str(self.home),
            ]), 0)
        self.owner = ProfileRegistry(self.home / "config.toml").default_profile_id()
        self.layout = VaultLayout(self.home, self.owner)
        self.store = SQLiteRecordStore(self.layout.database_file)
        self.ingest = IngestionService(
            athlete_id=self.owner, store=self.store, raw_dir=self.layout.raw,
        ).ingest
        self.index = tracks.TrackIndex(self.home)

    def test_polling_sync_duplicate_correction_retirement_and_incremental_decode(self):
        first = activity(1, [(0, 40, 10), (5, 40.0001, 10)])
        second = activity(2, [(0, 41, 11), (5, 41.0002, 11)], start=START + timedelta(days=1))
        blank = self.index.snapshot()
        self.assertEqual(blank["total"], 0)
        self.ingest(SyncBatch((first,)))
        with patch.object(tracks, "_decode", wraps=tracks._decode) as decode:
            version = self.index.version()
            self.assertNotEqual(blank["version"], version)
            decode.assert_not_called()
            snap = self.index.snapshot()
            self.assertEqual(snap["version"], version)
            self.assertEqual(snap["start"], "2024-01-01")
            self.assertEqual(snap["runs"][0]["date"], "2024-01-01")
            self.assertEqual(snap["runs"][0]["distance_m"], 2100.5)
            self.assertEqual(snap["runs"][0]["segments"], [[[40, 10], [40.0001, 10]]])
            for private in ("filtered", "source_id", self.owner, str(self.home)):
                self.assertNotIn(private, json.dumps(snap))
            self.assertEqual(self.ingest(SyncBatch((first,))).duplicates, 1)
            self.assertEqual(self.index.version(), version)
            self.assertEqual(self.index.snapshot(), snap)
            self.ingest(SyncBatch((second,)))
            new = self.index.snapshot()
            self.assertEqual(new["daily_counts"], {"2024-01-01": 1, "2024-01-02": 1})
            self.assertEqual(decode.call_count, 2)
            revised = activity(1, [(0, 42, 10), (5, 42.0002, 10)])
            self.assertEqual(self.ingest(SyncBatch((revised,))).updated, 1)
            change = self.index.snapshot()
            self.assertNotEqual(new["version"], change["version"])
            self.assertEqual(change["total"], 2)
            self.assertEqual(change["runs"][0]["segments"][0][0], [42, 10])
            self.assertEqual(decode.call_count, 3)
            self.store.retire(change["runs"][0]["id"])
            after = self.index.snapshot()
            self.assertEqual(after["total"], 1)
            self.assertEqual(after["runs"], new["runs"][1:])
            self.assertEqual(decode.call_count, 3)

    def test_late_raw_file_hash_verification_and_symlink_rejection(self):
        batch = SyncBatch((activity(3, [(0, -1, 2), (3, -1.0001, 2)]),))
        result = self.ingest(batch, raw_staging_dir=self.layout.raw / "stage")
        staged, destination = result.staged_raw_files[0]
        pending = self.index.snapshot()
        self.assertEqual(pending["total"], 1)
        self.assertEqual(pending["runs"], [])
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.symlink_to(staged)
        self.assertEqual(self.index.snapshot()["runs"], [])
        destination.unlink()
        destination.write_bytes(staged.read_bytes() + b" ")
        self.assertEqual(self.index.snapshot()["runs"], [])
        staged.replace(destination)
        self.assertNotEqual(self.index.version(), pending["version"])
        self.assertEqual(len(self.index.snapshot()["runs"]), 1)
        destination.unlink()
        self.assertEqual(self.index.snapshot()["runs"], [])

    def test_partial_indoor_and_unrelated_records_are_not_new_map_area(self):
        initial = self.index.version()
        self.ingest(SyncBatch((
            activity(4, [(0, 2, 3), (1, 2, 3.0001)], sport="cycling"),
            activity(5, [], start=datetime.now(UTC) + timedelta(days=2)),
        )))
        self.store.save(CanonicalRecord.create(
            athlete_id="other", kind="activity", occurred_at=START, data={"sport": "running"},
        ))
        self.assertEqual(initial, self.index.version())
        self.ingest(SyncBatch((
            activity(6, [], sport="treadmill_running"),
            activity(7, [(0, 2, 3)]),
        )))
        snap = self.index.snapshot()
        self.assertEqual(snap["total"], 2)
        self.assertEqual(snap["daily_distance_m"], {"2024-01-01": 4201.0})
        self.assertEqual(snap["runs"], [])
        self.ingest(SyncBatch((activity(7, [(0, 2, 3), (1, 2, 3.0001)]),)))
        self.assertEqual(self.index.snapshot()["total"], 2)
        self.assertEqual(len(self.index.snapshot()["runs"]), 1)

    def test_run_subtypes_count_toward_volume_but_only_outdoor_runs_reveal_terrain(self):
        outdoor = ("track_running", "ultra_run")
        indoor = ("indoor_running", "virtual_run", "treadmill_running")
        # Even virtual events can contain plausible, but non-geographic, coordinates.
        self.ingest(SyncBatch(tuple(
            activity(i, [(0, 2, 3), (5, 2, 3.0001)], sport=kind,
                     start=START + timedelta(minutes=20 * i))
            for i, kind in enumerate(outdoor + indoor, 1)
        )))
        dashboard = records.dashboard(self.home, all_history=True)
        rows = {r["sport_type"]: r for r in dashboard["activities"]}
        self.assertEqual(set(rows), set(outdoor + indoor))
        for kind, row in rows.items():
            self.assertEqual(row["sport"], "running", kind)
            self.assertAlmostEqual(row["pace_min_per_km"], 15 / 2.1005, places=3)
        with patch.object(tracks, "_decode", wraps=tracks._decode) as decode:
            snap = self.index.snapshot()
            self.assertEqual(decode.call_count, len(outdoor))
        self.assertEqual(snap["total"], 5)
        self.assertEqual(snap["daily_distance_m"], {"2024-01-01": 5 * 2100.5})
        self.assertEqual([r["id"] for r in snap["runs"]], [rows[k]["id"] for k in outdoor])
        for kind in indoor:
            report = route_peers.compare(self.index, rows[kind]["id"])
            self.assertEqual(report["status"], "no_gps", kind)

    def test_display_pace_does_not_promote_track_running_to_prescription_evidence(self):
        self.assertEqual(normalize_sport("track_running"), "other")
        run = CanonicalRecord.create(
            athlete_id=self.owner, kind="activity", occurred_at=START,
            data={"sport": "track_running", "duration_min": 30, "distance_m": 6000,
                  "laps": [{"duration_min": 5, "distance_m": 1000}] * 6},
        )
        self.store.save(run)
        detail = records.session(self.home, run.record_id)
        self.assertEqual(detail["activity"]["sport"], "running")
        self.assertEqual(detail["activity"]["sport_type"], "track_running")
        self.assertEqual(detail["laps"][0]["pace_min_per_km"], 5)
        self.assertIsNone(detail["aerobic"])

    def test_missing_distance_is_not_zero(self):
        self.store.save(CanonicalRecord.create(
            athlete_id=self.owner, kind="activity", occurred_at=START,
            data={"sport": "running"},
        ))
        self.assertEqual(self.index.snapshot()["daily_distance_m"], {"2024-01-01": None})

    def test_missing_coordinates_jumps_pauses_and_clock_reversal_split_segments(self):
        samples = [
            (0, 0, 0), (1, True, 8), (2, 181, 6), (3, 12, 6), (4, 12.0001, 6),
            (5, 12.0001, None), (6, 12.0002, 6), (7, 12.0003, 6),
            (8, 12.8, 6), (9, 12.8001, 6), (100, 12.8002, 6), (101, 12.8003, 6),
            (95, 12.8004, 6), (96, 12.8005, 6),
        ]
        self.ingest(SyncBatch((activity(8, samples),)))
        segments = self.index.snapshot()["runs"][0]["segments"]
        self.assertEqual([len(segment) for segment in segments], [2, 2, 2, 2, 2])
        self.assertEqual(segments[0][0], [12, 6])
        self.assertEqual(segments[-1][-1], [12.8005, 6])

    def test_original_fit_fallback_respects_timer_and_negative_longitude(self):
        content = io.BytesIO()
        with zipfile.ZipFile(content, "w") as archive:
            archive.writestr("sample.FIT", FIT)
        self.ingest(SyncBatch((
            activity(9, [], original=content.getvalue()),
            replace(activity(10, [], start=START + timedelta(days=1),
                             original=content.getvalue()), source="garmin-global"),
            activity(11, [], original=b"broken"),
        )))
        before = self.layout.database_file.stat().st_mtime_ns
        self.layout.database_file.chmod(0o400)
        snap = self.index.snapshot()
        self.assertEqual(snap["total"], 3)
        self.assertEqual(len(snap["runs"]), 2)
        for run in snap["runs"]:
            self.assertEqual(run["segments"], [
                [[-25, 22.5], [-25.0001, 22.5]], [[-25.0003, 22.5], [-25.0004, 22.5]],
            ])
        self.assertEqual(self.layout.database_file.stat().st_mtime_ns, before)
        self.assertEqual(self.layout.database_file.stat().st_mode & 0o777, 0o400)
