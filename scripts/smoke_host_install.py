"""Install one release into isolated paths and verify both user host adapters.

This exercises installers and actual packaged MCP processes, not model behavior
inside either desktop client. Does not change HOME or real host configuration.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


def _run(args: list[str], env: dict[str, str], *, timeout: int = 240) -> dict[str, object]:
    result = subprocess.run(args, env=env, capture_output=True, text=True,
                            timeout=timeout, check=False)
    if result.returncode:
        raise RuntimeError("隔离安装未完成：" + (result.stderr or result.stdout)[-1000:])
    return json.loads(result.stdout.splitlines()[-1])


def smoke(archive_path: Path) -> dict[str, object]:
    if sys.platform != "darwin":
        raise RuntimeError("Installer smoke requires macOS; Windows needs separate qualification")
    with tempfile.TemporaryDirectory(prefix="trimate-host-smoke-") as tmp:
        root = Path(tmp).resolve()
        bundle = root / "bundle"
        with zipfile.ZipFile(archive_path) as archive:
            for name in archive.namelist():
                if Path(name).is_absolute() or ".." in Path(name).parts:
                    raise ValueError("unsafe release member")
            archive.extractall(bundle)
        host_home, vault, app = root / "host-home", root / "vault", root / "app"
        env = {**{key: value for key, value in os.environ.items() if key != "PYTHONPATH"},
               "TRIMATE_APP_HOME": str(app),
               "TRIMATE_HOST_HOME": str(host_home), "ATHLETE_GROWTH_HOME": str(vault),
               "DSH_HOME": str(host_home / ".dsh"), "UV_CACHE_DIR": str(root / "cache")}
        harness_patch = host_home / ".dsh/profiles/desktop/cordis.patch.yml"
        harness_patch.parent.mkdir(parents=True)
        original_patch = (
            "# unrelated host settings\n- id: custom\n  config:\n    cwd: !!js process.cwd()\n"
        )
        harness_patch.write_text(original_patch)
        workbuddy_config = host_home / ".workbuddy/mcp.json"
        workbuddy_config.parent.mkdir()
        workbuddy_config.write_text('{"mcpServers":{"other":{"command":"keep"}}}')
        installer = bundle / "install/macOS/安装Trimate.command"
        first = _run(["bash", str(installer), "--automated", "deepseek-harness"], env)
        assert first["local_mcp_probe"] is True
        assert harness_patch.read_text().startswith(original_patch)
        sentinel = vault / "user-note.txt"
        sentinel.write_text("preserve user data")
        second = _run(["bash", str(installer), "--automated", "workbuddy"], env)
        assert second["local_mcp_probe"] is True and second["profile_created"] is False
        skills = Path(second["workspace"]) / ".workbuddy/skills"
        assert len(list(skills.glob("*/SKILL.md"))) == 17
        assert sentinel.read_text() == "preserve user data"
        assert json.loads(workbuddy_config.read_text())["mcpServers"]["other"]["command"] == "keep"
        cli = app / "venv/bin/athlete-growth"
        results = {}
        for host in ("deepseek-harness", "workbuddy"):
            checked = _run([
                str(cli), "host-check", "--host", host, "--data-home", str(vault),
                "--host-home", str(host_home), "--dsh-home", str(host_home / ".dsh"),
            ], env)
            assert checked["mcp_runtime_verified"] is True
            assert checked["tool_verified_in_host"] is False
            results[host] = {
                "packaged_mcp_verified": True,
                "engine": checked["runtime"]["engine_version"],
                "agent": checked["runtime"]["agent"]["version"],
            }
        return {"isolated_install_and_upgrade": "passed", "hosts": results,
                "real_host_model_acceptance": "pending", "real_configuration_changed": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    print(json.dumps(smoke(parser.parse_args().archive), ensure_ascii=False, indent=2))
