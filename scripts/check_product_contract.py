"""Verify product definitions and runtime contracts without any user data."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

from athlete_growth import __version__
from athlete_growth.experience.bundle import load_manifest
from athlete_growth.interfaces.host.catalog import CAPABILITY_VERSION
from athlete_growth.interfaces.mcp.registry import tool_catalog


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text())
    manifest = load_manifest()
    agent = manifest["agent"]
    assert isinstance(agent, dict)
    if project["project"]["version"] != __version__:
        raise ValueError("engine runtime version differs from pyproject")
    if agent["version"] != (root / "packaging/release-version.txt").read_text().strip():
        raise ValueError("Agent version differs from consumer release")
    tools = tool_catalog()
    print(json.dumps({
        "engine_version": __version__, "agent_version": agent["version"],
        "capability_version": CAPABILITY_VERSION, "tool_count": len(tools),
        "read_only_tools": sum(tool["annotations"]["readOnlyHint"] for tool in tools),
        "definitions_and_dependencies": "passed",
        "real_host_behavior": "requires_separate_acceptance",
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
