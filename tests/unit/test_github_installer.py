from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tomllib
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
VERSION = (ROOT / "packaging/release-version.txt").read_text().strip()
ARCHIVE = f"Trimate-V{VERSION}.zip"


class InstallerContractTests(unittest.TestCase):
    def test_both_installers_and_public_instructions_match_the_release(self) -> None:
        from athlete_growth.interfaces.host.catalog import CAPABILITY_VERSION
        from athlete_growth.interfaces.mcp.registry import tool_catalog

        docs = (ROOT / "INSTALL.md").read_text(encoding="utf-8")
        release = "https://github.com/haoqizhu1998/Trimate-Engine/releases/download"
        self.assertIn(f"{release}/V{VERSION}/{ARCHIVE}", docs)
        self.assertIn("install/macOS/打开Trimate.command", docs)
        self.assertIn("install/Windows/Open-Trimate.cmd", docs)
        github = ROOT / "packaging/github"
        base = "https://raw.githubusercontent.com/haoqizhu1998/Trimate-Engine"
        for script in ("install-macos.sh", "install-windows.ps1"):
            self.assertIn(f"{base}/V{VERSION}/packaging/github/{script}", docs)
        mac = (github / "install-macos.sh").read_text(encoding="utf-8")
        windows = (github / "install-windows.ps1").read_bytes()
        self.assertIn(f'VERSION="{VERSION}"', mac)
        self.assertTrue(windows.startswith(b"\xef\xbb\xbf"))
        self.assertIn(f"$Version = '{VERSION}'", windows.decode("utf-8-sig"))
        self.assertIn(f"--version {VERSION}", docs)
        self.assertIn(f"-Version {VERSION}", docs)
        self.assertIn("bin/athlete-growth\" web --open", docs)
        self.assertIn('Scripts\\athlete-growth.exe" web --open', docs)
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertIn(f"引擎 **{project['project']['version']}**", docs)
        self.assertIn(f"Agent **{VERSION}**", docs)
        self.assertIn(f"能力契约 **{CAPABILITY_VERSION}**", docs)
        self.assertIn(f"工具 **{len(tool_catalog())}**", docs)


@unittest.skipUnless(shutil.which("bash") and shutil.which("shasum"), "needs POSIX tools")
class GithubInstallerTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = TemporaryDirectory(prefix="trimate-download-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.fixture = self.root / "release"
        self.fixture.mkdir()
        archive = self.fixture / ARCHIVE
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("release.json", json.dumps({"release_version": VERSION}))
        self.digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        self.write_checksum(self.digest)
        helper = self.root / "fake-transport.py"
        helper.write_text('''import json, os, shutil, sys, zipfile
from pathlib import Path
name, *args = sys.argv[1:]
fixture = Path(os.environ['TRIMATE_TEST_RELEASE'])
if name == 'uname':
    print('Darwin')
elif name == 'curl':
    out_index = args.index('-o')
    url = args[out_index-1]
    with (fixture/'requests.log').open('a') as log:
        log.write(url+'\\n')
    shutil.copyfile(fixture/url.rsplit('/',1)[1], args[out_index+1])
elif name == 'ditto':
    with zipfile.ZipFile(args[-2]) as z:
        z.extractall(args[-1])
elif name == 'plutil':
    print(json.loads(Path(args[-1]).read_text())['release_version'])
''')
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        for name in ("uname", "curl", "ditto", "plutil"):
            command = bin_dir / name
            command.write_text(
                "#!/bin/sh\nexec " + shlex.quote(sys.executable) + " "
                + shlex.quote(str(helper)) + " " + shlex.quote(name) + ' "$@"\n'
            )
            command.chmod(0o700)
        self.env = {**os.environ, "PATH": str(bin_dir)+os.pathsep+os.environ["PATH"],
                    "TMPDIR": str(self.root), "TRIMATE_TEST_RELEASE": str(self.fixture)}

    def write_checksum(self, digest: str) -> None:
        (self.fixture / "SHA256SUMS.txt").write_text(f"{digest}  {ARCHIVE}\n")

    def run_download(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(ROOT / "packaging/github/install-macos.sh"), *args],
            capture_output=True, text=True, env=self.env, timeout=15, check=False,
        )

    def test_pinned_release_is_verified_and_extracted_without_installing(self) -> None:
        result = self.run_download("--host", "workbuddy", "--download-only")
        self.assertEqual(result.returncode, 0, result.stderr)
        path = Path(result.stdout.strip())
        self.assertEqual(json.loads((path/"release.json").read_text())["release_version"], VERSION)
        requests = (self.fixture / "requests.log").read_text().splitlines()
        base = f"https://github.com/haoqizhu1998/Trimate-Engine/releases/download/V{VERSION}"
        self.assertEqual(requests, [f"{base}/{ARCHIVE}", f"{base}/SHA256SUMS.txt"])

    def test_corrupted_archive_is_rejected_before_extraction(self) -> None:
        self.write_checksum("0"*64)
        result = self.run_download("--host", "deepseek-harness", "--download-only")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SHA-256", result.stderr)
        self.assertFalse(list(self.root.glob("trimate-github.*/bundle")))

    def test_version_mismatch_is_rejected(self) -> None:
        archive = self.fixture / ARCHIVE
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("release.json", json.dumps({"release_version": "1.6.0"}))
        self.write_checksum(hashlib.sha256(archive.read_bytes()).hexdigest())
        result = self.run_download("--host", "workbuddy", "--download-only")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("版本", result.stderr)

    def test_invalid_host_or_tag_does_not_download(self) -> None:
        for args in (("--host", "web"), ("--host", "workbuddy", "--version", "../main")):
            self.assertNotEqual(self.run_download(*args).returncode, 0)
        self.assertFalse((self.fixture / "requests.log").exists())


if __name__ == "__main__":
    unittest.main()
