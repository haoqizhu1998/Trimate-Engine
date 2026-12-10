from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]


@unittest.skipUnless(shutil.which("bash") and shutil.which("shasum"), "needs POSIX tools")
class GithubInstallerTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = TemporaryDirectory(prefix="trimate-download-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.fixture = self.root / "release"
        self.fixture.mkdir()
        archive = self.fixture / "Trimate-V1.19.0.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("release.json", json.dumps({"release_version": "1.19.0"}))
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
        (self.fixture / "SHA256SUMS.txt").write_text(f"{digest}  Trimate-V1.19.0.zip\n")

    def run_download(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(ROOT / "packaging/github/install-macos.sh"), *args],
            capture_output=True, text=True, env=self.env, timeout=15, check=False,
        )

    def test_pinned_release_is_verified_and_extracted_without_installing(self) -> None:
        result = self.run_download("--host", "workbuddy", "--download-only")
        self.assertEqual(result.returncode, 0, result.stderr)
        path = Path(result.stdout.strip())
        self.assertEqual(json.loads((path/"release.json").read_text())["release_version"], "1.19.0")
        requests = (self.fixture / "requests.log").read_text().splitlines()
        self.assertEqual(requests, [
            "https://github.com/haoqizhu1998/Trimate-Engine/releases/download/V1.19.0/Trimate-V1.19.0.zip",
            "https://github.com/haoqizhu1998/Trimate-Engine/releases/download/V1.19.0/SHA256SUMS.txt",
        ])

    def test_corrupted_archive_is_rejected_before_extraction(self) -> None:
        self.write_checksum("0"*64)
        result = self.run_download("--host", "deepseek-harness", "--download-only")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SHA-256", result.stderr)
        self.assertFalse(list(self.root.glob("trimate-github.*/bundle")))

    def test_version_mismatch_is_rejected(self) -> None:
        archive = self.fixture / "Trimate-V1.19.0.zip"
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
