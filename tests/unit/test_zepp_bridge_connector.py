from __future__ import annotations

import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from athlete_growth.adapters.storage import SQLiteRecordStore
from athlete_growth.adapters.zepp_bridge import ZeppBridgeConnector
from athlete_growth.application.ingest import IngestionService
from athlete_growth.ports.data_source import SyncWindow


class FakeGateway:
    def __init__(self, *, version: str = "zeppbridge.records.v2") -> None:
        self.version = version
        self.calls: list[str] = []

    def status(self) -> object:
        return {"ok": True}

    def sync(self) -> object:
        self.calls.append("sync")
        return {"ok": True, "channels": [{"channel": "official", "status": "success"}]}

    def export(self, start: date, end: date) -> object:
        self.calls.append("export")
        return {
            "records_version": self.version,
            "data": {
                "workouts": [{
                    "workout_id": "w-1", "source": "official",
                    "start_time": "2026-11-28T07:00:00+08:00",
                    "end_time": "2026-11-28T08:00:00+08:00",
                    "workout_type": "running", "moving_seconds": 3600,
                    "distance_meters": 10000, "avg_hr": 145,
                    "laps": [{"distance_m": 1000, "duration_min": 5.5}],
                    "samples": [{"timestamp": "2026-11-28T07:00:00+08:00",
                                 "heart_rate": 130}],
                }],
                "sleep_sessions": [{
                    "sleep_id": "s-1", "source": "official",
                    "start_time": "2026-11-27T23:00:00+08:00",
                    "end_time": "2026-11-28T06:00:00+08:00",
                    "duration_minutes": 420,
                }],
                "daily_metrics": [{
                    "date": "2026-11-28", "metric": "steps", "value": 8000,
                    "unit": "count", "source": "official",
                }],
                "metric_samples": [{
                    "metric": "hrv_rmssd", "timestamp": "2026-11-28T05:00:00+08:00",
                    "value": 52, "unit": "ms", "source": "official",
                }],
            },
        }


class ZeppBridgeConnectorTests(unittest.TestCase):
    def test_sync_then_export_preserves_detail_and_metric_semantics(self) -> None:
        gateway = FakeGateway()
        connector = ZeppBridgeConnector(timezone_name="Asia/Shanghai", gateway=gateway)
        batch = connector.sync(SyncWindow(date(2026, 11, 28), date(2026, 11, 28)), None)
        self.assertEqual(gateway.calls, ["sync", "export"])
        self.assertEqual(len(batch.records), 4)
        activity = next(row for row in batch.records if row.kind == "activity")
        self.assertEqual(activity.source_id, "w-1")
        self.assertEqual(activity.canonical_payload["distance_m"], 10000)
        self.assertEqual(activity.canonical_payload["lap_count"], 1)
        self.assertEqual(activity.canonical_payload["recorded_sample_count"], 1)
        sleep = next(row for row in batch.records if row.kind == "sleep")
        self.assertEqual(sleep.canonical_payload["sleep_seconds"], 25200)
        hrv = next(row for row in batch.records if row.kind == "hrv-series")
        self.assertNotIn("last_night_avg_ms", hrv.canonical_payload)
        self.assertEqual(hrv.canonical_payload["sample_count"], 1)

    def test_repeated_poll_is_idempotent(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            connector = ZeppBridgeConnector(
                timezone_name="Asia/Shanghai", gateway=FakeGateway()
            )
            batch = connector.sync(SyncWindow(date(2026, 11, 28), date(2026, 11, 28)), None)
            store = SQLiteRecordStore(root / "athlete.sqlite3")
            ingestion = IngestionService(
                athlete_id="synthetic", store=store, raw_dir=root / "raw",
                timezone_name="Asia/Shanghai",
            )
            self.assertEqual(ingestion.ingest(batch).inserted, 4)
            self.assertEqual(ingestion.ingest(batch).duplicates, 4)
            self.assertEqual(len(store.list_current("synthetic")), 4)

    def test_unknown_contract_fails_closed(self) -> None:
        connector = ZeppBridgeConnector(gateway=FakeGateway(version="v3"))
        with self.assertRaisesRegex(ValueError, "Unsupported ZeppBridge records contract"):
            connector.sync(SyncWindow(date(2026, 11, 28), date(2026, 11, 28)), None)


if __name__ == "__main__":
    unittest.main()
