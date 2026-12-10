"""Compose user-authorized on-demand connectors outside the business use case."""

from __future__ import annotations

from pathlib import Path

from athlete_growth.adapters.apple_health_hub import AppleHealthHubConnector
from athlete_growth.adapters.huawei_mcp import HuaweiMcpConnector
from athlete_growth.adapters.suunto_local import SuuntoConnector
from athlete_growth.adapters.zepp_bridge import ZeppBridgeConnector
from athlete_growth.ports.data_source import DataSourceConnector


def device_source(source: str, *, home: Path, timezone_name: str) -> DataSourceConnector:
    if source == "suunto":
        return SuuntoConnector(timezone_name=timezone_name)
    if source == "zepp":
        return ZeppBridgeConnector(timezone_name=timezone_name)
    if source == "huawei-health":
        return HuaweiMcpConnector(timezone_name=timezone_name)
    if source == "apple-health":
        return AppleHealthHubConnector(home=home, timezone_name=timezone_name)
    raise ValueError("unsupported device source")
