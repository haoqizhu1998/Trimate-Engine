"""Describe the actual server contract without reading personal data."""

from athlete_growth import __version__
from athlete_growth.experience.bundle import load_manifest
from athlete_growth.interfaces.host.catalog import CAPABILITY_VERSION
from athlete_growth.interfaces.mcp.registry import tool_catalog


def runtime_status() -> dict[str, object]:
    tools = tool_catalog()
    try:
        manifest = load_manifest()
        agent = manifest["agent"]
        skills = manifest["skills"]
        assert isinstance(skills, list)
        skill_count: int | None = len(skills)
        definition_status = "consistent"
    except (OSError, ValueError):
        agent = None
        skill_count = None
        definition_status = "invalid_or_unavailable; check local product definitions"
    return {
        "engine_version": __version__, "mcp_server_version": __version__,
        "agent": agent, "capability_version": CAPABILITY_VERSION,
        "tool_count": len(tools), "tools": [tool["name"] for tool in tools],
        "skill_count": skill_count, "definition_status": definition_status,
        "host_instruction_load_status": "not_observable_from_server",
        "device_authorization_status": "not_checked",
    }
