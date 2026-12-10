"""Generate host-specific loading paths from one product definition."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath

from athlete_growth import __version__
from athlete_growth.experience.bundle import EXPERIENCE, load_manifest
from athlete_growth.interfaces.mcp.registry import tool_catalog

from .files import FilePlan, read_regular

STATE_FILE = ".trimate-host.json"


def workspace_files(host: str) -> tuple[dict[str, bytes], dict[str, object]]:
    manifest = load_manifest()
    skills = manifest["skills"]
    agent = manifest["agent"]
    assert isinstance(skills, list) and isinstance(agent, dict)
    files: dict[str, bytes] = {}
    native_roots = (".dsh",) if host == "deepseek-harness" else (".workbuddy", ".codebuddy")
    for path in sorted(EXPERIENCE.rglob("*")):
        if not path.is_file() or path.name == ".DS_Store" or "__pycache__" in path.parts:
            continue
        if path.is_symlink():
            raise ValueError("product assets must not be symlinks")
        relative = path.relative_to(EXPERIENCE).as_posix()
        content = path.read_bytes()
        files[f"experience/{relative}"] = content
        if relative.startswith(("skills/", "docs/")) or relative == "host-contract.md":
            # WorkBuddy 5.11 discovers .workbuddy/skills; retain the documented
            # CodeBuddy layout as a compatibility copy for earlier clients.
            for native in native_roots:
                files[f"{native}/{relative}"] = content
    routes = "\n".join(
        f'- `{skill["id"]}`：`experience/{skill["source"]}`' for skill in skills
    )
    entry = (
        "# Trimate 用户工作区\n\n"
        f"常驻入口标识：Trimate Agent {agent['version']}。\n"
        "本工作区用于用户的运动训练与成长。每个新对话都以 Trimate 身份服务；"
        "产品研发在独立 Codex 源码项目中进行。\n"
        "完整产品定义位于 `experience/`；下文中的 `docs/`、`host-contract.md` "
        "等产品相对路径以该目录为基准。场景 Skill 从宿主目录按需加载，"
        "也可按下列完整路径读取。\n"
        "MCP 工具可能带宿主前缀，以实际工具目录映射同名能力，不能编造工具。"
        "新对话先调用 `get_runtime_status` 核对版本和实际工具，再按意图继续；"
        "没有工具成功结果时不能声称读取、保存或同步了个人数据。\n\n"
        + (EXPERIENCE / "agent.md").read_text(encoding="utf-8")
        + "\n\n## 场景方法位置\n\n" + routes + "\n"
    )
    files["AGENTS.md"] = entry.encode()
    files["tool-catalog.json"] = (
        json.dumps({"tools": tool_catalog()}, ensure_ascii=False, indent=2) + "\n"
    ).encode()
    if host == "workbuddy":
        files["CODEBUDDY.md"] = entry.encode()
        files[".codebuddy/agents/trimate.md"] = (
            '---\nname: trimate\ndescription: Endurance training and athlete growth companion\n'
            'displayName:\n  zh: Trimate\n  en: Trimate\nprofession:\n'
            '  zh: 耐力运动与成长教练\n  en: Endurance training companion\n---\n\n' + entry
        ).encode()
    files["开始使用.md"] = (
        "# 开始使用 Trimate\n\n"
        "在所选 AI 客户端将本目录作为项目/工作区打开，信任本工作区并新建对话，"
        "发送：开始使用 Trimate，检查运行版本与数据连接状态。\n\n"
        "常驻入口和场景方法均已安装到本目录。首次 MCP 配置后可能需要重启宿主。"
        "本机设置完成不代表模型已读取指令或设备已授权，须在对话中实际调用工具验证。\n"
    ).encode()
    return files, manifest


def plan_workspace(plan: FilePlan, workspace: Path, host: str) -> dict[str, object]:
    files, manifest = workspace_files(host)
    marker = read_regular(workspace / STATE_FILE)
    previous: dict[str, str] = {}
    if marker is not None:
        try:
            state = json.loads(marker)
            if not isinstance(state, dict):
                raise ValueError("工作区安装记录格式不受支持，已保留原内容")
            if state.get("host") != host or state.get("schema_version") != 1:
                raise ValueError("工作区属于其他安装或版本")
            previous = state["files"]
            if not isinstance(previous, dict):
                raise ValueError("invalid workspace manifest")
        except (KeyError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError("工作区安装记录无法读取，已保留原内容") from exc
    for name, digest in previous.items():
        if not isinstance(name, str) or not isinstance(digest, str):
            raise ValueError("invalid managed workspace entry")
        relative = PurePosixPath(name)
        if relative.is_absolute() or ".." in relative.parts or "\\" in name:
            raise ValueError("invalid managed workspace path")
        current = read_regular(workspace / name)
        if current is not None and hashlib.sha256(current).hexdigest() != digest:
            raise ValueError("工作区产品文件被手动修改，已保留；请使用新目录安装")
        if name not in files:
            plan.add(workspace / name, None)
    for name, content in files.items():
        current = read_regular(workspace / name)
        if name not in previous and current is not None and current != content:
            raise ValueError("工作区存在同名文件，已保留；请使用空目录安装")
        plan.add(workspace / name, content)
    skills = manifest["skills"]
    assert isinstance(skills, list)
    state = {
        "schema_version": 1, "host": host, "engine_version": __version__,
        "agent": manifest["agent"],
        "skill_count": len(skills),
        "files": {name: hashlib.sha256(content).hexdigest() for name, content in files.items()},
    }
    plan.add(
        workspace / STATE_FILE, (json.dumps(state, ensure_ascii=False, indent=2)+"\n").encode()
    )
    return state
