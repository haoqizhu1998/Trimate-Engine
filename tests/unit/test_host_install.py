from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import yaml

from athlete_growth.adapters.host_install import configure_host
from athlete_growth.adapters.host_install.check import check_host
from athlete_growth.adapters.host_install.deepseek import _block
from athlete_growth.adapters.host_install.files import FilePlan, replace_file
from athlete_growth.adapters.host_install.service import unconfigure_host
from athlete_growth.adapters.host_install.workspace import STATE_FILE, workspace_files
from athlete_growth.interfaces.mcp.registry import tool_catalog


class HostInstallTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.home = self.root / "user"
        self.vault = self.home / "vault"

    def configure(self, host: str, **kwargs):
        return configure_host(host=host, data_home=self.vault, user_home=self.home, **kwargs)

    def test_both_hosts_get_persistent_entry_and_native_scene_skills(self) -> None:
        for host, native in (("workbuddy", ".workbuddy"), ("deepseek-harness", ".dsh")):
            result = self.configure(host)
            workspace = Path(result["workspace"])
            self.assertIn("# Trimate Agent", (workspace / "AGENTS.md").read_text())
            self.assertEqual(len(list((workspace / native / "skills").glob("*/SKILL.md"))), 17)
            self.assertTrue((workspace / native / "docs/method-execution-contract.md").is_file())
            self.assertTrue((workspace / "experience/manifest.json").is_file())
            self.assertFalse((workspace / "SKILL.md").exists())
            self.assertFalse(result["tool_verified_in_host"])
            if host == "workbuddy":
                self.assertTrue((workspace / "CODEBUDDY.md").is_file())
                self.assertTrue((workspace / ".codebuddy/agents/trimate.md").is_file())
                self.assertEqual(
                    (workspace / ".codebuddy/skills/training-plan/SKILL.md").read_bytes(),
                    (workspace / ".workbuddy/skills/training-plan/SKILL.md").read_bytes(),
                )
            self.assertEqual(self.configure(host)["files_changed"], 0)

    def test_workbuddy_preserves_other_connections_and_private_backup(self) -> None:
        path = self.home / ".workbuddy/mcp.json"
        path.parent.mkdir(parents=True)
        original = '{"mcpServers":{"other":{"url":"https://example.test/mcp"}}}\n'
        path.write_text(original)
        self.configure("workbuddy")
        document = json.loads(path.read_text())
        self.assertEqual(document["mcpServers"]["other"]["url"], "https://example.test/mcp")
        self.assertEqual(path.with_name(path.name+".trimate.bak").read_text(), original)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_harness_preserves_comments_custom_tags_and_has_one_managed_entry(self) -> None:
        path = self.home / ".dsh/profiles/desktop/cordis.patch.yml"
        path.parent.mkdir(parents=True)
        original = "# user config\n- id: existing\n  config:\n    path: !!js process.cwd()\n"
        path.write_text(original)
        self.configure("deepseek-harness")
        content = path.read_text()
        self.assertTrue(content.startswith(original))
        self.configure("deepseek-harness")
        self.assertEqual(path.read_text(), content)
        self.assertEqual(content.count('"id":"trimate-mcp"'), 1)
        node = yaml.compose(content, Loader=yaml.BaseLoader)
        self.assertIsInstance(node, yaml.SequenceNode)

    def test_empty_flow_patch_and_windows_paths_are_valid_yaml(self) -> None:
        path = self.home / ".dsh/profiles/desktop/cordis.patch.yml"
        path.parent.mkdir(parents=True)
        path.write_text("# settings\n[]\n")
        result = self.configure("deepseek-harness", workspace=self.root / "目录 with space")
        self.assertTrue(result["configured"])
        document = yaml.safe_load(path.read_text())
        self.assertEqual(document[0]["insert"][0]["config"]["cwd"], result["workspace"])
        python = Path(r"C:\Program Files\Trimate\python.exe")
        parsed = yaml.safe_load(_block(python, Path(r"C:\用户\data"), Path(r"C:\Trimate")))
        self.assertEqual(parsed[0]["insert"][0]["config"]["command"], str(python))

    def test_conflicting_or_invalid_config_does_not_create_partial_workspace(self) -> None:
        for text in ("{bad json", '{"mcpServers":{"athlete-growth":{"command":"other"}}}'):
            path = self.home / ".workbuddy/mcp.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            with self.assertRaises(ValueError):
                self.configure("workbuddy")
            self.assertEqual(path.read_text(), text)
            self.assertFalse((self.vault / "hosts/workbuddy/workspace" / STATE_FILE).exists())

    def test_harness_collision_and_manual_edit_are_preserved(self) -> None:
        path = self.home / ".dsh/profiles/desktop/cordis.patch.yml"
        path.parent.mkdir(parents=True)
        original = '- id: custom\n  config:\n    serverName: athlete_growth\n'
        path.write_text(original)
        with self.assertRaisesRegex(ValueError, "同名"):
            self.configure("deepseek-harness")
        self.assertEqual(path.read_text(), original)
        path.write_text("[]\n")
        self.configure("deepseek-harness")
        edited = path.read_text().replace('"transport":"stdio"', '"transport":"other"')
        path.write_text(edited)
        with self.assertRaisesRegex(ValueError, "手动修改"):
            self.configure("deepseek-harness")
        self.assertEqual(path.read_text(), edited)

    def test_upgrade_preserves_notes_and_refuses_modified_product_files(self) -> None:
        result = self.configure("workbuddy")
        root = Path(result["workspace"])
        (root / "我的笔记.md").write_text("keep")
        self.configure("workbuddy")
        self.assertEqual((root / "我的笔记.md").read_text(), "keep")
        (root / "AGENTS.md").write_text("user-edited")
        with self.assertRaisesRegex(ValueError, "手动修改"):
            self.configure("workbuddy")
        self.assertEqual((root / "AGENTS.md").read_text(), "user-edited")

    def test_version_upgrade_replaces_only_previously_managed_files(self) -> None:
        result = self.configure("workbuddy")
        root = Path(result["workspace"])
        (root / "personal.txt").write_text("keep")
        updated, manifest = workspace_files("workbuddy")
        updated["AGENTS.md"] += b"\nUpdated product method.\n"
        updated["new-product-file.md"] = b"new"
        with patch("athlete_growth.adapters.host_install.workspace.workspace_files",
                   return_value=(updated, manifest)):
            self.assertGreater(self.configure("workbuddy")["files_changed"], 0)
        self.assertIn("Updated product method", (root / "AGENTS.md").read_text())
        self.assertEqual((root / "personal.txt").read_text(), "keep")

    def test_transaction_rolls_back_after_an_io_failure(self) -> None:
        first, second = self.root / "first", self.root / "second"
        first.write_bytes(b"before")
        plan = FilePlan()
        plan.add(first, b"after")
        plan.add(second, b"new")
        def fail_second(path, content):
            if path == second and content == b"new":
                raise OSError("synthetic disk error")
            replace_file(path, content)
        with (
            patch("athlete_growth.adapters.host_install.files.replace_file", fail_second),
            self.assertRaises(OSError),
        ):
            plan.commit()
        self.assertEqual(first.read_bytes(), b"before")
        self.assertFalse(second.exists())

    def test_harness_cannot_retarget_another_users_vault(self) -> None:
        installed = self.configure("deepseek-harness")
        path = Path(installed["config_path"])
        original = path.read_bytes()
        other = self.home / "another-vault"
        with self.assertRaisesRegex(ValueError, "此数据仓"):
            configure_host(host="deepseek-harness", data_home=other, user_home=self.home)
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse(other.exists())

    def test_local_probe_starts_actual_mcp_but_does_not_claim_host_acceptance(self) -> None:
        self.configure("workbuddy")
        result = check_host(host="workbuddy", data_home=self.vault, user_home=self.home,
                            python_executable=Path(sys.executable))
        self.assertTrue(result["mcp_runtime_verified"], result)
        self.assertFalse(result["instruction_load_verified_in_host"])
        self.assertFalse(result["device_authorization_verified"])
        self.assertEqual(result["runtime"]["tool_count"], len(tool_catalog()))

    def test_symlink_configuration_is_not_followed(self) -> None:
        path = self.home / ".workbuddy/mcp.json"
        path.parent.mkdir(parents=True)
        outside = self.root / "outside"
        outside.write_text("{}")
        path.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "符号链接"):
            self.configure("workbuddy")
        self.assertEqual(outside.read_text(), "{}")

    def test_disconnect_preserves_workspace_and_other_host_configuration(self) -> None:
        for host in ("workbuddy", "deepseek-harness"):
            installed = self.configure(host)
            result = unconfigure_host(host=host, data_home=self.vault, user_home=self.home)
            self.assertTrue(result["connection_removed"])
            self.assertTrue((Path(installed["workspace"]) / "AGENTS.md").is_file())
            self.assertFalse(unconfigure_host(
                host=host, data_home=self.vault, user_home=self.home,
            )["connection_removed"])


if __name__ == "__main__":
    unittest.main()
