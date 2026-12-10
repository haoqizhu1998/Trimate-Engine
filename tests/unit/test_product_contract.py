from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from athlete_growth.experience.bundle import _skill_body, build_bundle, load_manifest
from athlete_growth.interfaces.host.runtime_status import runtime_status
from athlete_growth.interfaces.mcp import server
from athlete_growth.interfaces.mcp.registry import tool_catalog


class ProductContractTests(unittest.TestCase):
    def test_runtime_status_is_available_without_a_user_vault(self) -> None:
        with TemporaryDirectory() as tmp:
            home = Path(tmp) / "absent"
            result = server.call_tool("get_runtime_status", {}, home)
            self.assertEqual(result["tool_count"], len(tool_catalog()))
            self.assertIn("query_device_source", result["tools"])
            self.assertEqual(result["engine_version"], server.SERVER_VERSION)
            self.assertEqual(result["host_instruction_load_status"],
                             "not_observable_from_server")
            self.assertFalse(home.exists())

    def test_exported_schema_is_current_and_callers_cannot_mutate_registry(self) -> None:
        original = tool_catalog()
        modified = tool_catalog()
        modified[0]["inputSchema"]["properties"]["injected"] = {"type": "string"}
        self.assertEqual(tool_catalog(), original)
        with TemporaryDirectory() as tmp:
            output = build_bundle(Path(tmp))
            for path in (output / "generic", output / "codex" / "experience"):
                data = json.loads((path / "tool-catalog.json").read_text())
                self.assertEqual(data["tools"], original)
                self.assertTrue((path / "docs" / "method-execution-contract.md").is_file())

    def test_skill_version_drift_fails_instead_of_shipping(self) -> None:
        with TemporaryDirectory() as tmp:
            skill = Path(tmp) / "SKILL.md"
            skill.write_text('---\nname: example\ndescription: test\nmetadata:\n'
                             '  version: "1.0.0"\n---\nbody\n')
            with self.assertRaisesRegex(ValueError, "version differs"):
                _skill_body(skill, "example", "2.0.0")

    def test_skill_responsibilities_do_not_reintroduce_direct_storage_or_plan_duplication(self):
        manifest = load_manifest()
        skills = {item["id"]: item for item in manifest["skills"]}
        root = Path(__file__).resolve().parents[2] / "experience"
        memory = (root / skills["training-memory"]["source"]).read_text()
        for old_table in ("body_status_logs", "workout_logs", "ai_feedback"):
            self.assertNotIn(old_table, memory)
        self.assertIn("待确认记录", memory)
        self.assertIn("confirm_training_memory", memory)
        goals = skills["athlete-goal-plan"]["required_tools"]
        self.assertNotIn("preview_plan", goals)
        self.assertIn("preview_plan", skills["training-plan"]["required_tools"])
        self.assertIn("get_device_connection_status", runtime_status()["tools"])


if __name__ == "__main__":
    unittest.main()
