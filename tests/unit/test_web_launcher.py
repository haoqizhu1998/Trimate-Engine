"""Exercise the ZIP's Web entry in a synthetic home, with no network or browser."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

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
        shutil.copy(PACKAGING / "common/check-web-install.py", self.bundle)
        self.wheel = self.bundle / "athlete_growth-0.22.0-py3-none-any.whl"
        with ZipFile(self.wheel, "w") as archive:
            archive.writestr("athlete_growth-0.22.0.dist-info/METADATA",
                             "Name: athlete-growth\nVersion: 0.22.0\n")
            archive.writestr("athlete_growth/interfaces/web/static/index.html", "new page")
            archive.writestr("athlete_growth/interfaces/web/static/app.js", "new app")
            archive.writestr("athlete_growth/interfaces/web/server.py", "# new server")
        self.env = {
            "HOME": str(self.root), "TRIMATE_APP_HOME": str(self.app),
            "PATH": f"{self.root}:/usr/bin:/bin",
            "TEST_PYTHON": sys.executable,
        }
        uv = self.root / "uv"
        uv.write_text(
            '#!/bin/bash\nset -eu\necho "$1" >> "$HOME/uv.log"\n'
            'bin="$TRIMATE_APP_HOME/venv/bin"\n'
            'if [ "$1" = venv ]; then\n'
            '  "$TEST_PYTHON" -m venv --without-pip "$TRIMATE_APP_HOME/venv"\n'
            'elif [ "$1" = pip ] && [ -z "${SKIP_INSTALL:-}" ]; then\n'
            '  site=$("$bin/python" -I -c "import site; print(site.getsitepackages()[0])")\n'
            '  "$bin/python" -I -m zipfile -e "${!#}" "$site"\n'
            '  cp "$HOME/cli" "$bin/athlete-growth"\n'
            'fi\n'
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

    def install(self):
        result = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        return next((self.app / "venv/lib").glob("python*/site-packages"))

    def test_same_engine_runs_offline_and_newer_engine_never_downgrades(self):
        site = self.install()
        self.install()
        info = site / "athlete_growth-0.22.0.dist-info/METADATA"
        info.write_text("Name: athlete-growth\nVersion: 0.23.0\n")
        (site / "athlete_growth/interfaces/web/static/index.html").write_text("next release")
        self.install()
        self.assertEqual((self.root / "uv.log").read_text(), "venv\npip\n")
        self.assertEqual((self.root / "launch.log").read_text(), "web --open\n" * 3)

    def test_previous_engine_upgrades_once_and_preserves_profile(self):
        site = self.install()
        profile = self.root / ".athlete-growth/profile"
        profile.parent.mkdir()
        profile.write_text("synthetic")
        info = site / "athlete_growth-0.22.0.dist-info/METADATA"
        info.write_text("Name: athlete-growth\nVersion: 0.21.1\n")
        self.install()
        self.install()
        self.assertIn("Version: 0.22.0", info.read_text())
        self.assertEqual(profile.read_text(), "synthetic")
        self.assertEqual((self.root / "uv.log").read_text(), "venv\npip\npip\n")

    def test_same_version_replaces_stale_and_missing_web_files(self):
        web = self.install() / "athlete_growth/interfaces/web"
        (web / "static/app.js").write_text("old app")
        self.install()
        self.assertEqual((web / "static/app.js").read_text(), "new app")
        (web / "static/index.html").unlink()
        self.install()
        self.assertEqual((web / "static/index.html").read_text(), "new page")
        self.assertEqual((self.root / "uv.log").read_text(), "venv\npip\npip\npip\n")

    def test_install_returning_success_without_refresh_never_starts_stale_page(self):
        web = self.install() / "athlete_growth/interfaces/web"
        (web / "static/index.html").write_text("stale page")
        self.env["SKIP_INSTALL"] = "1"
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("版本核对失败", result.stderr)
        self.assertEqual((self.root / "launch.log").read_text(), "web --open\n")

    def test_mixed_wheels_request_clean_extraction_before_install_or_launch(self):
        (self.bundle / "athlete_growth-0.21.1-py3-none-any.whl").touch()
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("完整解压到空目录", result.stdout)
        self.assertFalse((self.root / "uv.log").exists())
        self.assertFalse((self.root / "launch.log").exists())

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
        self.assertIn("$wheels.Count -ne 1", script)
        self.assertIn("'check-web-install.py'", script)
        self.assertIn("if ((Get-TrimateWebStatus) -eq 'ready')", script)
        self.assertIn("if ((Get-TrimateWebStatus) -ne 'ready')", script)
        self.assertLess(script.index("& $cli web --open"), script.index("$uvCommand"))
        self.assertLess(script.rindex("& $cli web --open"), script.index("bootstrap-local.py"))
