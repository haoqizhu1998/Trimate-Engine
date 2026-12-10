"""Compose a dedicated user workspace with a local host MCP entry."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from .deepseek import plan_deepseek, plan_remove_deepseek
from .files import FilePlan, read_regular
from .workspace import plan_workspace

HOSTS = ("deepseek-harness", "workbuddy")


def _root(path: Path) -> Path:
    path = path.expanduser().absolute()
    if path.is_symlink():
        raise ValueError("安装目录是符号链接，已保留原内容")
    return path.resolve()


def configure_host(
    *, host: str, data_home: Path, workspace: Path | None = None,
    python_executable: Path | None = None, user_home: Path | None = None,
    dsh_home: Path | None = None, dsh_profile: str = "desktop",
) -> dict[str, object]:
    if host not in HOSTS:
        raise ValueError("unsupported installation host")
    home = _root(user_home or Path.home())
    vault = _root(data_home)
    root = _root(workspace or vault / "hosts" / host / "workspace")
    python = (python_executable or Path(sys.executable)).expanduser().absolute()
    if not python.is_file():
        raise ValueError("Trimate Python runtime is unavailable")
    plan = FilePlan()
    state = plan_workspace(plan, root, host)
    if host == "deepseek-harness":
        harness = _root(dsh_home or Path(os.environ.get("DSH_HOME", str(home / ".dsh"))))
        config = plan_deepseek(
            plan, python=python, data_home=vault, workspace=root,
            dsh_home=harness, profile=dsh_profile,
        )
    else:
        config = home / ".workbuddy" / "mcp.json"
        original = read_regular(config)
        try:
            document = json.loads(original) if original is not None else {}
            if not isinstance(document, dict):
                raise ValueError("invalid WorkBuddy config")
            servers = document.setdefault("mcpServers", {})
            if not isinstance(servers, dict):
                raise ValueError("invalid WorkBuddy servers")
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError("WorkBuddy 配置无法解析，已保留原配置") from exc
        expected = {
            "type": "stdio", "command": str(python),
            "args": ["-m", "athlete_growth.interfaces.mcp.server"],
            "env": {"ATHLETE_GROWTH_HOME": str(vault)},
        }
        previous = servers.get("athlete-growth")
        # Upgrade only an existing Trimate entry for this exact user's vault.
        if previous is not None and previous != expected and not (
                isinstance(previous, dict)
                and previous.get("args") == expected["args"]
                and previous.get("env") == expected["env"]
                and previous.get("type") == "stdio"
        ):
            raise ValueError("WorkBuddy 同名连接属于其他配置或数据仓，已保留")
        servers["athlete-growth"] = expected
        plan.add(config, (json.dumps(document, ensure_ascii=False, indent=2)+"\n").encode(),
                 backup=True)
    changed = plan.commit()
    return {
        "host": host, "configured": True,
        "workspace": str(root), "config_path": str(config),
        "engine_version": state["engine_version"], "agent": state["agent"],
        "files_changed": changed, "instructions_installed": True,
        "skills_installed": state["skill_count"], "mcp_configured": True,
        "tool_verified_in_host": False, "instruction_load_verified_in_host": False,
        "host_reload_required": True,
        "next_step": "在所选客户端打开 workspace 为项目，信任后新建对话并调用 get_runtime_status。",
    }


def unconfigure_host(
    *, host: str, data_home: Path, dsh_home: Path | None = None,
    dsh_profile: str = "desktop", user_home: Path | None = None,
) -> dict[str, object]:
    if host not in HOSTS:
        raise ValueError("unsupported installation host")
    home, vault = _root(user_home or Path.home()), _root(data_home)
    plan = FilePlan()
    if host == "deepseek-harness":
        removed = plan_remove_deepseek(
            plan, dsh_home=_root(dsh_home or Path(os.environ.get("DSH_HOME", str(home/".dsh")))),
            profile=dsh_profile, data_home=vault,
        )
    else:
        path = home / ".workbuddy/mcp.json"
        content = read_regular(path)
        document = json.loads(content) if content else {}
        if not isinstance(document, dict):
            raise ValueError("WorkBuddy 配置无法解析，已保留原配置")
        servers = document.get("mcpServers", {})
        if not isinstance(servers, dict):
            raise ValueError("WorkBuddy 连接器配置无法解析，已保留原配置")
        entry = servers.get("athlete-growth")
        removed = entry is not None
        if removed:
            if not (
                isinstance(entry, dict)
                and entry.get("args") == ["-m", "athlete_growth.interfaces.mcp.server"]
                and entry.get("env") == {"ATHLETE_GROWTH_HOME": str(vault)}
            ):
                raise ValueError("WorkBuddy 同名连接不属于此数据仓，已保留")
            del servers["athlete-growth"]
            plan.add(path, (json.dumps(document,ensure_ascii=False,indent=2)+"\n").encode(),
                     backup=True)
    plan.commit()
    return {"host": host, "connection_removed": removed,
            "workspace_and_user_data_preserved": True, "host_reload_required": removed}
