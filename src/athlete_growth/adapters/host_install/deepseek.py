"""Preserve a Cordis patch verbatim except for our checksummed MCP block."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import yaml
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

from .files import FilePlan, read_regular

BEGIN = "# >>> Trimate managed MCP >>>"
END = "# <<< Trimate managed MCP <<<"
SERVER = "athlete_growth"
ROW_ID = "trimate-mcp"


def _parse(text: str) -> Node | None:
    if len(text.encode()) > 1024 * 1024:
        raise ValueError("Harness 配置过大，已保留原配置")
    try:
        # compose never constructs Python or JavaScript objects. Unknown Cordis
        # tags remain nodes; the original text, comments and expressions survive.
        node = yaml.compose(text, Loader=yaml.BaseLoader)
    except (yaml.YAMLError, RecursionError) as exc:
        raise ValueError("Harness YAML 无法解析，已保留原配置") from exc
    if node is not None and not isinstance(node, SequenceNode):
        raise ValueError("Harness patch 必须是 YAML 列表，已保留原配置")
    return node


def _check_collisions(root: Node | None) -> None:
    pending = [root] if root is not None else []
    seen: set[int] = set()
    while pending:
        node = pending.pop()
        if id(node) in seen:
            continue
        seen.add(id(node))
        if len(seen) > 20_000:
            raise ValueError("Harness 配置结构过于复杂，已保留原配置")
        if isinstance(node, MappingNode):
            keys: set[str] = set()
            for key, value in node.value:
                if isinstance(key, ScalarNode):
                    if key.value in keys:
                        raise ValueError("Harness 配置含重复键，已保留原配置")
                    keys.add(key.value)
                    if (
                        key.value in {SERVER, "athlete-growth"}
                        or key.value == "id" and isinstance(value, ScalarNode)
                        and value.value == ROW_ID
                        or key.value == "serverName" and isinstance(value, ScalarNode)
                        and value.value in {SERVER, "athlete-growth"}
                    ):
                        raise ValueError("Harness 已有同名 Trimate 连接，已保留原配置")
                pending.extend((key, value))
        elif isinstance(node, SequenceNode):
            pending.extend(node.value)


def _block(python: Path, data_home: Path, workspace: Path) -> str:
    row = {
        "insert": [{
            "id": ROW_ID, "name": "@deepseek-ai/dsh-mcp-client",
            "config": {
                "serverName": SERVER, "transport": "stdio", "command": str(python),
                "args": ["-m", "athlete_growth.interfaces.mcp.server"],
                "env": {"ATHLETE_GROWTH_HOME": str(data_home)}, "cwd": str(workspace),
                "toolCallTimeoutMs": 300_000,
            },
        }],
    }
    # JSON flow values are valid YAML and quote Windows backslashes safely.
    body = "- " + json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n"
    digest = hashlib.sha256(body.encode()).hexdigest()
    return f"{BEGIN}\n# sha256: {digest}\n{body}{END}\n"


def _check_owned_row(body: str, data_home: Path) -> None:
    try:
        value = json.loads(body.removeprefix("- "))["insert"][0]
        config = value["config"]
        owned = (
            value["id"] == ROW_ID and value["name"] == "@deepseek-ai/dsh-mcp-client"
            and config["serverName"] == SERVER and config["transport"] == "stdio"
            and config["args"] == ["-m", "athlete_growth.interfaces.mcp.server"]
            and config["env"] == {"ATHLETE_GROWTH_HOME": str(data_home)}
        )
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise ValueError("Harness Trimate 配置不是本产品生成的格式，已保留") from exc
    if not owned:
        raise ValueError("Harness Trimate 连接不属于此数据仓，已保留")


def plan_deepseek(
    plan: FilePlan, *, python: Path, data_home: Path, workspace: Path,
    dsh_home: Path, profile: str,
) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", profile):
        raise ValueError("invalid Harness profile name")
    path = dsh_home / "profiles" / profile / "cordis.patch.yml"
    original = read_regular(path)
    try:
        text = original.decode("utf-8") if original is not None else ""
    except UnicodeError as exc:
        raise ValueError("Harness 配置不是 UTF-8，已保留原配置") from exc
    _parse(text)
    replacement = _block(python, data_home, workspace)
    if BEGIN in text or END in text:
        if text.count(BEGIN) != 1 or text.count(END) != 1:
            raise ValueError("Harness Trimate 配置标记异常，已保留原配置")
        start, finish = text.index(BEGIN), text.index(END) + len(END)
        if finish < start:
            raise ValueError("Harness Trimate 配置标记异常，已保留原配置")
        owned = text[start:finish] + "\n"
        parts = owned.splitlines(keepends=True)
        if len(parts) != 4 or parts[1] != (
            "# sha256: " + hashlib.sha256(parts[2].encode()).hexdigest() + "\n"
        ):
            raise ValueError("Harness Trimate 配置被手动修改，已保留原配置")
        _check_owned_row(parts[2], data_home)
        # Refuse a second, unmanaged connection elsewhere in the same patch.
        _check_collisions(_parse(text[:start] + text[finish:]))
        after = text[finish:]
        if after.startswith("\n"):
            after = after[1:]
        updated = text[:start] + replacement + after
    else:
        node = _parse(text)
        _check_collisions(node)
        if isinstance(node, SequenceNode) and node.flow_style:
            if node.value:
                raise ValueError("Harness 使用非空 flow 列表，请使用新的 profile 或块状 patch")
            text = text[:node.start_mark.index] + text[node.end_mark.index:]
        if re.search(r"^\.\.\.\s*(?:#.*)?$", text, re.MULTILINE):
            raise ValueError("Harness patch 含显式文档结束符，已保留原配置")
        updated = text + ("\n" if text and not text.endswith("\n") else "") + replacement
    _parse(updated)
    plan.add(path, updated.encode(), backup=True)
    return path


def plan_remove_deepseek(
    plan: FilePlan, *, dsh_home: Path, profile: str, data_home: Path,
) -> bool:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", profile):
        raise ValueError("invalid Harness profile name")
    path = dsh_home / "profiles" / profile / "cordis.patch.yml"
    original = read_regular(path)
    if original is None:
        return False
    text = original.decode("utf-8")
    _parse(text)
    if BEGIN not in text and END not in text:
        return False
    if text.count(BEGIN) != 1 or text.count(END) != 1:
        raise ValueError("Harness Trimate 配置标记异常，已保留原配置")
    start, finish = text.index(BEGIN), text.index(END)+len(END)
    parts = (text[start:finish]+"\n").splitlines(keepends=True)
    if len(parts) != 4 or parts[1] != (
        "# sha256: " + hashlib.sha256(parts[2].encode()).hexdigest() + "\n"
    ):
        raise ValueError("Harness Trimate 配置已修改，不能自动移除")
    _check_owned_row(parts[2], data_home)
    after = text[finish:]
    if after.startswith("\n"):
        after = after[1:]
    updated = text[:start] + after
    _parse(updated)
    plan.add(path, updated.encode(), backup=True)
    return True
