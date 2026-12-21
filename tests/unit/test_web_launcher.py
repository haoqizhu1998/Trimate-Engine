"""Exercise the ZIP's Web entry in a synthetic home, with no network or browser."""

import shutil
import subprocess
import sys
import tempfile
import unittest
import venv
from pathlib import Path

PACKAGING = Path(__file__).resolve().parents[2] / "packaging"


@unittest.skipIf(sys.platform == "win32", "Tests the macOS shell entry")
class WebLauncherTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.bundle = self.root / "Trimate 包"
        self.bundle.mkdir()
        self.app = self.root / "app home"
        self.launcher = self.bundle / "打开Trimate.command"
        for path in (self.launcher, self.bundle / "安装Trimate.command"):
            shutil.copyfile(PACKAGING / "macos" / path.name, path)
        self.wheel = self.bundle / "athlete_growth-0.21.1-py3-none-any.whl"
        self.wheel.touch()
        self.env = {
            "HOME": str(self.root), "TRIMATE_APP_HOME": str(self.app),
            "PATH": f"{self.root}:/usr/bin:/bin",
        }
        uv = self.root / "uv"
        uv.write_text(
            '#!/bin/bash\nset -eu\necho "$1" >> "$HOME/uv.log"\n'
            'bin="$TRIMATE_APP_HOME/venv/bin"\nmkdir -p "$bin"\n'
            'if [ "$1" = pip ]; then cp "$HOME/cli" "$bin/athlete-growth"; fi\n'
        )
        uv.chmod(0o700)
        cli = self.root / "cli"
        cli.write_text('#!/bin/bash\necho "$*" >> "$HOME/launch.log"\n')
        cli.chmod(0o700)

    def launch(self):
        return subprocess.run(
            ["/bin/bash", str(self.launcher)], env=self.env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=10, check=False,
        )

    def test_new_install_skips_host_and_profile(self):
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / "uv.log").read_text(), "venv\npip\n")
        self.assertEqual((self.root / "launch.log").read_text(), "web --open\n")
        self.assertFalse((self.root / ".athlete-growth").exists())
        self.assertFalse((self.app / "开始使用.command").exists())

    def test_cached_same_or_newer_engine_runs_offline_and_older_engine_upgrades(self):
        home = self.app / "venv"
        venv.EnvBuilder(with_pip=False, symlinks=True).create(home)
        shutil.copy(self.root / "cli", home / "bin/athlete-growth")
        site = next((home / "lib").glob("python*/site-packages"))
        (site / "athlete_growth/interfaces/web").mkdir(parents=True)
        info = site / "athlete_growth-0.21.1.dist-info"
        info.mkdir()
        for version in ("0.21.1", "0.22.0", "0.20.0"):
            with self.subTest(version=version):
                (info / "METADATA").write_text(f"Name: athlete-growth\nVersion: {version}\n")
                result = self.launch()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual((self.root / "uv.log").exists(), version == "0.20.0")
        self.assertEqual((self.root / "launch.log").read_text(), "web --open\n" * 3)
        (site / "athlete_growth/interfaces/web").rmdir()
        (info / "METADATA").write_text("Name: athlete-growth\nVersion: 0.21.1\n")
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / "uv.log").read_text(), "pip\npip\n")

    def test_missing_wheel_never_downloads_or_starts(self):
        self.wheel.unlink()
        self.assertNotEqual(self.launch().returncode, 0)
        self.assertFalse((self.root / "launch.log").exists())
        self.assertFalse((self.root / "uv.log").exists())


class WindowsWebLauncherTests(unittest.TestCase):
    def test_windows_web_branch_precedes_host_bootstrap(self):
        folder = PACKAGING / "windows"
        self.assertIn('"%~dp0Install-Windows.ps1" -Web', (folder / "Open-Trimate.cmd").read_text())
        script = (folder / "Install-Windows.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("$env:PYTHONUTF8 = '1'", script)
        self.assertIn("find_spec('athlete_growth.interfaces.web')", script)
        self.assertLess(script.index("& $cli web --open"), script.index("$uvCommand"))
        self.assertLess(script.rindex("& $cli web --open"), script.index("bootstrap-local.py"))
