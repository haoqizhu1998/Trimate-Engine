from __future__ import annotations

import json
import unittest
from contextlib import redirect_stdout
from datetime import UTC, datetime
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from athlete_growth.adapters.storage import ProfileRegistry, SQLiteRecordStore, VaultLayout
from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.interfaces.cli import main as cli_main
from athlete_growth.interfaces.mcp import server


class AerobicRunMCPTests(unittest.TestCase):
    def test_schema_accepts_readonly_targets_and_does_not_write_business_state(self):
        with TemporaryDirectory() as tmp:
            home = Path(tmp) / "vault"
            with redirect_stdout(StringIO()):
                self.assertEqual(
                    cli_main.main(
                        [
                            "init",
                            "--name",
                            "Synthetic",
                            "--timezone",
                            "UTC",
                            "--data-home",
                            str(home),
                        ]
                    ),
                    0,
                )
            athlete = ProfileRegistry(home / "config.toml").default_profile_id()
            store = SQLiteRecordStore(VaultLayout(home, athlete).database_file)
            record = CanonicalRecord.create(
                athlete_id=athlete,
                kind="activity",
                occurred_at=datetime(2026, 12, 1, tzinfo=UTC),
                data={
                    "sport": "running",
                    "session_type": "aerobic",
                    "duration_min": 30,
                    "distance_m": 5000,
                    "secret_route": "synthetic_do_not_expose",
                    "laps": [
                        {"duration_min": 5, "distance_m": 5000 / 6, "avg_hr": 140} for _ in range(6)
                    ],
                },
            )
            store.save(record)
            before = [r.record_id for r in store.list_current(athlete)]
            response = server.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "analyze_session",
                        "arguments": {
                            "record_id": record.record_id,
                            "aerobic_context": {
                                "target_hr_max_bpm": 145,
                                "target_source": "user_declared",
                                "rpe": 3,
                            },
                        },
                    },
                },
                home,
            )
            self.assertFalse(response["result"].get("isError", False), response)
            result = response["result"]["structuredContent"]
            self.assertEqual(
                result["aerobic_run_analysis"]["core_dimension_order"],
                ["intensity_control", "process_stability", "late_endurance_maintenance"],
            )
            self.assertIsNone(
                result["aerobic_run_analysis"]["target_comparison"]["time_in_target_percent"]
            )
            self.assertNotIn("secret_route", json.dumps(result))
            self.assertEqual([r.record_id for r in store.list_current(athlete)], before)
            schema = next(t for t in server.tool_catalog() if t["name"] == "analyze_session")
            self.assertIn("aerobic_context", schema["inputSchema"]["properties"])

    def test_malformed_context_is_rejected_before_analysis(self):
        with TemporaryDirectory() as tmp:
            response = server.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "analyze_session",
                        "arguments": {"record_id": "missing", "aerobic_context": {"rpe": True}},
                    },
                },
                Path(tmp),
            )
            self.assertTrue("error" in response or response.get("result", {}).get("isError"))


if __name__ == "__main__":
    unittest.main()
