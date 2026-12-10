"""Verify installed files and probe the actual packaged MCP without a model call."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from .deepseek import plan_deepseek
from .files import FilePlan, read_regular
from .service import HOSTS, _root
from .workspace import STATE_FILE


def check_host(
    *, host: str, data_home: Path, workspace: Path | None = None,
    python_executable: Path | None = None, user_home: Path | None = None,
    dsh_home: Path | None = None, dsh_profile: str = "desktop",
) -> dict[str, object]:
    if host not in HOSTS:
        raise ValueError("unsupported installation host")
    vault = _root(data_home)
    home = _root(user_home or Path.home())
    root = _root(workspace or vault / "hosts" / host / "workspace")
    python = (python_executable or Path(sys.executable)).absolute()
    try:
        raw = read_regular(root / STATE_FILE)
        state = json.loads(raw) if raw else None
        if not isinstance(state, dict) or state.get("host") != host:
            raise ValueError("workspace is not configured")
        files = state["files"]
        if not isinstance(files, dict):
            raise ValueError("invalid installation state")
        for relative, expected in files.items():
            target = root / relative
            if not target.resolve().is_relative_to(root):
                raise ValueError("invalid managed workspace path")
            content = read_regular(target)
            if content is None or hashlib.sha256(content).hexdigest() != expected:
                raise ValueError("workspace definition changed")
        if host == "deepseek-harness":
            plan = FilePlan()
            plan_deepseek(
                plan, python=python, data_home=vault, workspace=root,
                dsh_home=_root(dsh_home or Path(os.environ.get("DSH_HOME", str(home / ".dsh")))),
                profile=dsh_profile,
            )
            configured = not plan.changes
        else:
            raw_config = read_regular(home / ".workbuddy" / "mcp.json")
            doc = json.loads(raw_config) if raw_config else {}
            entry = doc.get("mcpServers", {}).get("athlete-growth", {})
            configured = (
                entry.get("command") == str(python)
                and entry.get("args") == ["-m", "athlete_growth.interfaces.mcp.server"]
                and entry.get("env") == {"ATHLETE_GROWTH_HOME": str(vault)}
                and entry.get("type") == "stdio"
            )
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {"host": host, "installed_files_verified": False,
                "mcp_configured": False, "mcp_runtime_verified": False,
                "next_step": "重新运行 host-configure；手动修改的文件不会被覆盖。"}
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {
            "name": "get_runtime_status", "arguments": {},
        }},
    ]
    runtime = None
    verified = False
    if configured:
        try:
            result = subprocess.run(
                [str(python), "-m", "athlete_growth.interfaces.mcp.server"],
                input="".join(json.dumps(item)+"\n" for item in requests),
                text=True, capture_output=True, timeout=30, check=False, cwd=root,
                env={**os.environ, "ATHLETE_GROWTH_HOME": str(vault)},
            )
            responses = {row["id"]: row for line in result.stdout.splitlines()
                         if (row := json.loads(line)).get("id") is not None}
            runtime = responses[3]["result"]["structuredContent"]
            names = {tool["name"] for tool in responses[2]["result"]["tools"]}
            verified = (
                result.returncode == 0 and responses[1].get("result") is not None
                and runtime["definition_status"] == "consistent"
                and runtime["engine_version"] == state["engine_version"]
                and runtime["agent"] == state["agent"]
                and names == set(runtime["tools"])
            )
        except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
            pass
    return {
        "host": host, "workspace": str(root), "installed_files_verified": True,
        "mcp_configured": configured, "mcp_runtime_verified": verified,
        "runtime": runtime,
        "tool_verified_in_host": False, "instruction_load_verified_in_host": False,
        "device_authorization_verified": False,
        "next_step": "在宿主打开 workspace，新建对话并实际调用 get_runtime_status。",
    }
