from __future__ import annotations

import sqlite3
import unittest
from contextlib import closing, redirect_stdout
from datetime import UTC, date, datetime
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import cast
from unittest.mock import patch

from athlete_growth.adapters.apple_health_hub import AppleHealthHubConnector, configure_health_hub
from athlete_growth.adapters.huawei_mcp import HuaweiMcpConnector
from athlete_growth.adapters.storage import ProfileRegistry, SQLiteRecordStore, VaultLayout
from athlete_growth.adapters.suunto_local import SuuntoConnector
from athlete_growth.adapters.zepp_bridge import ZeppBridgeConnector
from athlete_growth.domain.records import JsonValue
from athlete_growth.interfaces.cli import main as cli
from athlete_growth.interfaces.host import tools as host_tools
from athlete_growth.interfaces.mcp import server
from athlete_growth.ports.data_source import RawSourceRecord, SyncBatch, SyncWindow
from tests.unit.test_zepp_bridge_connector import FakeGateway as ZeppGateway

DAY = date(2026, 11, 28)
WINDOW = SyncWindow(DAY, DAY)


class SuuntoGateway:
    def workouts(self, since: date) -> list[dict[str, object]]:
        return [{
            "key": "workout-one", "startTime": 1795824000000,
            "totalTime": 3600, "totalDistance": 10000,
            "activityId": 1, "hrdata": {"avg": 142},
        }]

    def fit(self, workout_key: str) -> dict[str, JsonValue]:
        return {"laps": [{"distance_m": 1000, "duration_min": 5.5}]}


class HuaweiGateway:
    def call(self, tool: str, arguments: dict[str, object]) -> object:
        if tool == "get_login_status":
            return {"logged_in": True, "region": "cn"}
        if tool == "get_workouts":
            return [{"sport": "running", "start": "2026-11-28 07:00",
                     "duration_min": 60, "distance_km": 10, "kcal": 600}]
        if tool == "get_daily_health":
            return [{"date": "2026-11-28", "sleep": {"total_min": 420,
                     "hrv_ms": 52}, "heart_rate": {"resting": 52}}]
        if tool == "get_daily_activity":
            return [{"date": "2026-11-28", "steps": 9000}]
        if tool == "get_body_composition":
            return {"measurements": [{"time": "2026-11-28 06:00",
                                      "weight_kg": 70.0}]}
        raise AssertionError(tool)


class DeviceQueryTests(unittest.TestCase):
    def _init(self, home: Path) -> tuple[str, SQLiteRecordStore]:
        with redirect_stdout(StringIO()):
            self.assertEqual(cli.main([
                "init", "--name", "Synthetic", "--timezone", "Asia/Shanghai",
                "--data-home", str(home),
            ]), 0)
        athlete_id = ProfileRegistry(home / "config.toml").default_profile_id()
        assert athlete_id is not None
        return athlete_id, SQLiteRecordStore(VaultLayout(home, athlete_id).database_file)

    def _call(self, home: Path, source: str) -> dict[str, object]:
        response = server.handle_message({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "query_device_source", "arguments": {
                "source": source, "start_date": DAY.isoformat(),
                "end_date": DAY.isoformat(),
            }},
        }, home)
        assert response is not None
        result = response["result"]
        assert isinstance(result, dict), result
        assert "structuredContent" in result, result
        return cast(dict[str, object], result["structuredContent"])

    def test_suunto_query_persists_and_deduplicates(self) -> None:
        with TemporaryDirectory() as tmp:
            home = Path(tmp) / "vault"
            athlete_id, store = self._init(home)
            connector = SuuntoConnector(
                timezone_name="Asia/Shanghai", gateway=SuuntoGateway()
            )
            self.assertEqual(len(connector.sync(WINDOW, None).records), 1)
            with patch("athlete_growth.adapters.device_sources.SuuntoConnector",
                       return_value=connector):
                first = self._call(home, "suunto")
                second = self._call(home, "suunto")
            self.assertEqual(first["inserted"], 1)
            self.assertEqual(second["duplicates"], 1)
            records = store.list_current(athlete_id, kind="activity")
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0].data["distance_m"], 10000)
            self.assertEqual(len(cast(list[object], records[0].data["laps"])), 1)

    def test_huawei_query_persists_workout_and_wellness(self) -> None:
        with TemporaryDirectory() as tmp:
            home = Path(tmp) / "vault"
            athlete_id, store = self._init(home)
            connector = HuaweiMcpConnector(
                timezone_name="Asia/Shanghai", gateway=HuaweiGateway()
            )
            with patch("athlete_growth.adapters.device_sources.HuaweiMcpConnector",
                       return_value=connector):
                result = self._call(home, "huawei-health")
            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["inserted"], 6)
            records = store.list_current(athlete_id)
            self.assertEqual(len(records), 6)
            self.assertEqual(next(r for r in records if r.kind == "hrv")
                             .data["last_night_avg_ms"], 52)

    def test_zepp_query_uses_existing_bridge_and_deduplicates(self) -> None:
        with TemporaryDirectory() as tmp:
            home = Path(tmp) / "vault"
            athlete_id, store = self._init(home)
            gateway = ZeppGateway()
            connector = ZeppBridgeConnector(
                timezone_name="Asia/Shanghai", gateway=gateway
            )
            with patch("athlete_growth.adapters.device_sources.ZeppBridgeConnector",
                       return_value=connector):
                first = self._call(home, "zepp")
                second = self._call(home, "zepp")
            self.assertEqual(first["inserted"], 4)
            self.assertEqual(second["duplicates"], 4)
            self.assertEqual(len(store.list_current(athlete_id)), 4)
            self.assertEqual(gateway.calls, ["sync", "export", "sync", "export"])

    def test_missing_bridge_returns_status_and_writes_nothing(self) -> None:
        with TemporaryDirectory() as tmp:
            home = Path(tmp) / "vault"
            athlete_id, store = self._init(home)
            with patch("athlete_growth.adapters.device_sources.SuuntoConnector") as factory:
                factory.return_value.healthcheck.return_value.ok = False
                result = self._call(home, "suunto")
            self.assertEqual(result["status"], "unavailable_or_invalid")
            self.assertFalse(result["persisted"])
            self.assertEqual(store.list_current(athlete_id), [])

    def test_query_is_separate_from_background_cursor_and_preserves_failure_history(self) -> None:
        with TemporaryDirectory() as tmp:
            home = Path(tmp) / "vault"
            athlete_id, store = self._init(home)
            store.set_cursor(athlete_id, "suunto", "background-cursor", datetime.now(UTC))
            connector = SuuntoConnector(
                timezone_name="Asia/Shanghai", gateway=SuuntoGateway()
            )
            with patch("athlete_growth.adapters.device_sources.SuuntoConnector",
                       return_value=connector):
                self.assertEqual(self._call(home, "suunto")["inserted"], 1)
            self.assertEqual(store.get_cursor(athlete_id, "suunto"), "background-cursor")
            with patch("athlete_growth.adapters.device_sources.SuuntoConnector") as factory:
                factory.return_value.healthcheck.return_value.ok = False
                self.assertFalse(self._call(home, "suunto")["persisted"])
            status = host_tools.device_connection_status(home)
            suunto = next(item for item in status["on_demand"] if item["source"] == "suunto")
            self.assertEqual(suunto["last_query"]["status"], "unavailable_or_invalid")
            self.assertIsNotNone(suunto["last_query"]["last_success_at"])
            self.assertEqual(len(store.list_current(athlete_id)), 1)
            self.assertIn("not_checked", status["authorization_status"])

    def test_mismatched_source_and_failed_commit_do_not_persist_records(self) -> None:
        with TemporaryDirectory() as tmp:
            home = Path(tmp) / "vault"
            athlete_id, store = self._init(home)
            connector = SuuntoConnector(
                timezone_name="Asia/Shanghai", gateway=SuuntoGateway()
            )
            foreign = RawSourceRecord(
                source="zepp", kind="activity", source_id="foreign",
                occurred_at=datetime.now(UTC), payload={"sport": "running"},
            )
            with (
                patch("athlete_growth.adapters.device_sources.SuuntoConnector",
                      return_value=connector),
                patch.object(connector, "sync", return_value=SyncBatch((foreign,))),
            ):
                self.assertFalse(self._call(home, "suunto")["persisted"])
            self.assertEqual(store.list_current(athlete_id), [])
            with (
                patch("athlete_growth.adapters.device_sources.SuuntoConnector",
                      return_value=connector),
                patch("athlete_growth.adapters.storage.device_queries.IngestionService."
                      "promote_raw_files", side_effect=OSError("synthetic failure")),
            ):
                self.assertFalse(self._call(home, "suunto")["persisted"])
            self.assertEqual(store.list_current(athlete_id), [])
            self.assertIsNone(store.get_cursor(athlete_id, "suunto"))

    def test_apple_hub_local_query_without_manual_export(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "vault"
            athlete_id, store = self._init(home)
            database = root / "health.sqlite"
            with closing(sqlite3.connect(database)) as connection, connection:
                connection.executescript("""
                    CREATE TABLE samples(uuid TEXT, type TEXT, value REAL, unit TEXT,
                        start_ts TEXT, end_ts TEXT, source_name TEXT);
                    CREATE TABLE workouts(uuid TEXT, source TEXT, kind TEXT,
                        start_ts TEXT, duration_min REAL, distance_km REAL, kcal REAL);
                    CREATE TABLE sync_state(key TEXT);
                """)
                connection.execute("INSERT INTO workouts VALUES (?, ?, ?, ?, ?, ?, ?)",
                    ("ride-one", "healthkit", "cycling", "2026-11-28T08:00:00+08:00",
                     60, 30, 700))
                connection.executemany("INSERT INTO samples VALUES (?, ?, ?, ?, ?, ?, ?)", [
                    ("hrv-one", "HKQuantityTypeIdentifierHeartRateVariabilitySDNN",
                     55, "ms", "2026-11-28T06:00:00+08:00",
                     "2026-11-28T06:00:01+08:00", "Watch"),
                    ("step-one", "HKQuantityTypeIdentifierStepCount", 100, "count",
                     "2026-11-28T10:00:00+08:00", "2026-11-28T10:10:00+08:00", "Watch"),
                    ("sleep-one", "HKCategoryTypeIdentifierSleepAnalysis", 3, "",
                     "2026-11-27T23:00:00+08:00", "2026-11-28T06:00:00+08:00",
                     "Watch"),
                ])
            self.assertTrue(configure_health_hub(home, database)["connected"])
            connector = AppleHealthHubConnector(home=home, timezone_name="Asia/Shanghai")
            self.assertEqual(len(connector.sync(WINDOW, None).records), 4)
            with patch("athlete_growth.adapters.device_sources.AppleHealthHubConnector",
                       return_value=connector):
                first = self._call(home, "apple-health")
                second = self._call(home, "apple-health")
            self.assertEqual(first["inserted"], 4)
            self.assertEqual(second["duplicates"], 4)
            records = store.list_current(athlete_id)
            sleep = next(r for r in records if r.kind == "sleep")
            self.assertEqual(sleep.data["sleep_seconds"], 25200)
            self.assertEqual(len([r for r in records if r.kind == "steps-sample"]), 1)


if __name__ == "__main__":
    unittest.main()
