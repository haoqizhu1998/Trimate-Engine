from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from athlete_growth.experience.bundle import load_manifest
from athlete_growth.experience.workbuddy import (
    build_workbuddy_expert,
    build_workbuddy_local_skill,
)


def _web_wheel(wheel: Path, *, omit: str = "", empty: str = "", stale: str = "") -> None:
    source = Path(__file__).parents[2] / "src"
    web = source / "athlete_growth/interfaces/web"
    members = {
        "athlete_growth/interfaces/cli/main.py",
        "athlete_growth/adapters/ai/deepseek.py",
        *(p.relative_to(source).as_posix() for p in web.rglob("*.py")),
        *(p.relative_to(source).as_posix() for p in (web / "static").iterdir()
          if p.suffix in {".html", ".css", ".js"}),
    }
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("athlete_growth/experience/assets/agent.md", "agent")
        for name in sorted(members - {omit}):
            data = (source / name).read_bytes()
            if name == stale:
                data += b"\nold release"
            archive.writestr(name, b"" if name == empty else data)


class WorkBuddyReleaseTests(unittest.TestCase):
    def test_optional_coros_connection_uses_official_china_mcp(self) -> None:
        path = Path(__file__).parents[2] / "packaging" / "connectors" / "coros-cn-mcp.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(
            config["mcpServers"]["coros-cn"]["url"],
            "https://mcpcn.coros.com/mcp",
        )
        self.assertNotIn("token", path.read_text(encoding="utf-8").lower())

    def test_expert_contains_agent_skills_and_local_mcp(self) -> None:
        manifest = load_manifest()
        with tempfile.TemporaryDirectory() as tmp:
            root = build_workbuddy_expert(Path(tmp) / "expert")
            plugin = json.loads((root / ".codebuddy-plugin" / "plugin.json").read_text())
            self.assertEqual(plugin["expertType"], "agent")
            self.assertEqual(plugin["agentName"], "training-partner")
            self.assertEqual(plugin["author"]["email"], "contact@example.invalid")
            self.assertEqual(len(plugin["skills"]), len(manifest["skills"]))
            self.assertEqual(plugin["dependencies"]["mcpServers"], "./.mcp.json")
            avatar = (root / "avatars" / "training-partner.png").read_bytes()
            self.assertTrue(avatar.startswith(b"\x89PNG"))
            agent = (root / "agents" / "training-partner.md").read_text(encoding="utf-8")
            self.assertIn("name: training-partner", agent)
            self.assertIn("# Trimate Agent", agent)
            self.assertIn("get_onboarding_status", agent)
            self.assertTrue((root / "host-contract.md").is_file())
            self.assertTrue((root / "docs" / "endurance-training-methodology.md").is_file())
            for skill in manifest["skills"]:
                path = root / "skills" / skill["id"] / "SKILL.md"
                self.assertTrue(path.is_file(), skill["id"])
                self.assertIn("display_name:", path.read_text(encoding="utf-8"))
            mcp = json.loads((root / ".mcp.json").read_text())
            server = mcp["mcpServers"]["athlete-growth"]
            self.assertEqual(server["command"], "/bin/sh")
            self.assertIn("athlete-growth-mcp", server["args"][-1])
            self.assertNotIn(str(Path.home()), json.dumps(mcp))

    def test_local_skill_has_root_skill_and_preserves_scene_methods(self) -> None:
        manifest = load_manifest()
        with tempfile.TemporaryDirectory() as tmp:
            expert = build_workbuddy_expert(Path(tmp) / "expert")
            local = build_workbuddy_local_skill(Path(tmp) / "local", expert)
            self.assertTrue((local / "SKILL.md").is_file())
            self.assertIn("读取同目录 `agent.md`", (local / "SKILL.md").read_text())
            self.assertIn("# Trimate Agent", (local / "agent.md").read_text())
            self.assertEqual(
                {path.parent.name for path in (local / "skills").glob("*/SKILL.md")},
                {skill["id"] for skill in manifest["skills"]},
            )
            from scripts.build_consumer_release import _zip_contents

            archive_path = Path(tmp) / "skill.zip"
            _zip_contents(local, archive_path)
            with zipfile.ZipFile(archive_path) as archive:
                self.assertIn("SKILL.md", archive.namelist())
                self.assertIn("agent.md", archive.namelist())
                self.assertNotIn(".mcp.json", archive.namelist())

    def test_wheel_allowlist_rejects_unexpected_files(self) -> None:
        from scripts.build_consumer_release import _validate_product_wheel

        with tempfile.TemporaryDirectory() as tmp:
            wheel = Path(tmp) / "athlete_growth-0.1.0-py3-none-any.whl"
            with zipfile.ZipFile(wheel, "w") as archive:
                archive.writestr("athlete_growth/experience/assets/agent.md", "agent")
                archive.writestr("profiles/private.db", "private")
            with self.assertRaisesRegex(ValueError, "unexpected wheel member"):
                _validate_product_wheel(wheel)

    def test_wheel_rejects_incomplete_web_interface(self) -> None:
        from scripts.build_consumer_release import _validate_product_wheel

        with tempfile.TemporaryDirectory() as tmp:
            wheel = Path(tmp) / "athlete_growth-0.1.0-py3-none-any.whl"
            for name in (
                "athlete_growth/interfaces/cli/main.py",
                "athlete_growth/adapters/ai/deepseek.py",
                "athlete_growth/interfaces/web/server.py",
                "athlete_growth/interfaces/web/onboarding.py",
                "athlete_growth/interfaces/web/static/index.html",
                "athlete_growth/interfaces/web/static/app.js",
                "athlete_growth/interfaces/web/static/journey.css",
            ):
                for failure in ("omit", "empty"):
                    with self.subTest(name=name, failure=failure):
                        _web_wheel(wheel, **{failure: name})
                        with self.assertRaisesRegex(ValueError, "missing or empty") as caught:
                            _validate_product_wheel(wheel)
                        self.assertIn(name, str(caught.exception))

    def test_same_version_wheel_with_stale_ui_cannot_be_released(self) -> None:
        from scripts.build_consumer_release import _product_version, _validate_product_wheel

        with tempfile.TemporaryDirectory() as tmp:
            wheel = Path(tmp) / f"athlete_growth-{_product_version()}-py3-none-any.whl"
            _web_wheel(wheel, stale="athlete_growth/interfaces/web/static/app.js")
            with self.assertRaisesRegex(ValueError, "stale Web component: .*app.js"):
                _validate_product_wheel(wheel)

    def test_single_bundle_contains_host_neutral_agent_and_both_installers(self) -> None:
        from scripts.build_consumer_release import _product_version, _release_version, build_release

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            product_version = _product_version()
            release_version = _release_version()
            wheel = root / f"athlete_growth-{product_version}-py3-none-any.whl"
            _web_wheel(wheel)
            (root / "out").mkdir()
            (root / "out" / "Trimate-V0.0.1.zip").write_bytes(b"old release")
            outputs = build_release(root / "out", wheel)
            self.assertEqual(set(outputs), {"ai_conversation", "checksums"})
            bundle = outputs["ai_conversation"]
            self.assertEqual(bundle.parent, (root / "out").resolve())
            self.assertEqual(bundle.name, f"Trimate-V{release_version}.zip")
            self.assertEqual(set(bundle.parent.iterdir()), {bundle, outputs["checksums"]})
            self.assertEqual(
                outputs["checksums"].read_text(),
                f"{hashlib.sha256(bundle.read_bytes()).hexdigest()}  {bundle.name}\n",
            )
            with zipfile.ZipFile(bundle) as archive:
                names = set(archive.namelist())
                for path in (
                    "LICENSE", "NOTICE",
                    "install/macOS/LICENSE", "install/macOS/NOTICE",
                    "install/Windows/LICENSE", "install/Windows/NOTICE",
                ):
                    self.assertIn(path, names)
                self.assertIn("00-请AI先读.md", names)
                self.assertIn("00-给用户看.md", names)
                self.assertIn("宿主连接.md", names)
                release = json.loads(archive.read("release.json"))
                self.assertEqual(release["release_version"], release_version)
                self.assertEqual(release["engine_version"], product_version)
                self.assertIn("product/agent.md", names)
                self.assertIn("product/manifest.json", names)
                self.assertFalse(any("WorkBuddy-Skill.zip" in name for name in names))
                self.assertFalse(any("workbuddy-mcp.json" in name for name in names))
                self.assertIn("install/macOS/安装Trimate.command", names)
                launcher = archive.getinfo("install/macOS/打开Trimate.command")
                self.assertTrue((launcher.external_attr >> 16) & 0o100)
                self.assertIn(b"\r\n", archive.read("install/Windows/Open-Trimate.cmd"))
                welcome = archive.read("00-给用户看.md").decode("utf-8")
                self.assertIn(launcher.filename, welcome)
                self.assertIn("install/Windows/Open-Trimate.cmd", welcome)
                self.assertIn("install/Windows/Install-Windows.cmd", names)
                self.assertIn(
                    '"$HOME/.local/share/athlete-growth/venv/bin/athlete-growth" web --open',
                    archive.read("install/macOS/使用说明.md").decode("utf-8"),
                )
                self.assertIn(
                    r'& "$env:LOCALAPPDATA\AthleteGrowth\venv\Scripts\athlete-growth.exe"'
                    ' web --open',
                    archive.read("install/Windows/使用说明.md").decode("utf-8"),
                )
                self.assertIn("install/macOS/bootstrap-local.py", names)
                self.assertIn("install/Windows/bootstrap-local.py", names)
                probe = Path(__file__).parents[2] / "packaging/common/check-web-install.py"
                for platform in ("macOS", "Windows"):
                    self.assertEqual(
                        archive.read(f"install/{platform}/check-web-install.py"),
                        probe.read_bytes(),
                    )
                self.assertIn("install/macOS/Trimate常驻指令.md", names)
                self.assertIn("install/Windows/Trimate常驻指令.md", names)
                self.assertIn(f"install/macOS/{wheel.name}", names)
                self.assertIn(f"install/Windows/{wheel.name}", names)
                self.assertTrue(archive.read("install/Windows/Install-Windows.ps1").startswith(b"\xef\xbb\xbf"))
                self.assertIn(
                    "--automated",
                    archive.read("install/macOS/安装Trimate.command").decode("utf-8"),
                )
                self.assertIn("-Automated", archive.read("宿主连接.md").decode("utf-8"))
                manifest = json.loads(archive.read("product/manifest.json"))
                self.assertEqual(
                    {p.removeprefix("product/skills/").removesuffix("/SKILL.md") for p in names
                     if p.startswith("product/skills/") and p.endswith("/SKILL.md")},
                    {skill["id"] for skill in manifest["skills"]},
                )
                entry = archive.read("00-请AI先读.md").decode("utf-8")
                self.assertIn("压缩包不含用户数据", entry)
                self.assertIn("普通 GPT 网页对话", entry)
                self.assertFalse(any(".athlete-growth" in name for name in names))
                self.assertIsNone(archive.testzip())

    def test_release_rejects_wheel_with_wrong_product_version(self) -> None:
        from scripts.build_consumer_release import build_release

        with tempfile.TemporaryDirectory() as tmp:
            wheel = Path(tmp) / "athlete_growth-9.9.9-py3-none-any.whl"
            with zipfile.ZipFile(wheel, "w") as archive:
                archive.writestr("athlete_growth/experience/assets/agent.md", "agent")
            with self.assertRaisesRegex(ValueError, "expected an athlete-growth"):
                build_release(Path(tmp) / "out", wheel)


if __name__ == "__main__":
    unittest.main()
