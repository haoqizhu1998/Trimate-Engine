"""Host-independent query, provenance validation and persistence use case."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from subprocess import TimeoutExpired

from athlete_growth.ports.data_source import DataSourceConnector, SyncWindow
from athlete_growth.ports.device_query import DeviceQueryWriter

ON_DEMAND_SOURCES = frozenset({"suunto", "zepp", "huawei-health", "apple-health"})
SOURCE_SETUP = {
    "suunto": "Install suuntool and complete its local personal-account login, then retry.",
    "zepp": "Install ZeppBridge, authorize your account in its desktop app, then retry.",
    "huawei-health": (
        "Run the local Huawei Health MCP on loopback and authorize the user's "
        "Huawei ID for their region, then retry."
    ),
    "apple-health": (
        "Authorize an iPhone HealthKit collector and connect its local health-hub "
        "database with apple-health-hub-connect, then retry."
    ),
}


class DeviceQueryService:
    def __init__(
        self, *, connector_factory: Callable[[str], DataSourceConnector],
        writer: DeviceQueryWriter,
    ) -> None:
        self.connector_factory = connector_factory
        self.writer = writer

    def query(self, *, source: str, start: date, end: date) -> dict[str, object]:
        if source not in ON_DEMAND_SOURCES:
            raise ValueError("unsupported device query source")
        if end < start or (end - start).days > 30:
            raise ValueError("device query window must be 1 to 31 days")
        window = SyncWindow(start, end)
        try:
            connector = self.connector_factory(source)
            if connector.capabilities().source != source or not connector.healthcheck().ok:
                raise RuntimeError("device bridge is not authorized or unavailable")
            # Explicit date queries must not inherit the background sync cursor.
            batch = connector.sync(window, None)
            if any(record.source != source for record in batch.records):
                raise ValueError("external source returned mismatched provenance")
            result = self.writer.persist(
                batch, source=source, window=window, at=datetime.now(UTC)
            )
        except (OSError, RuntimeError, ValueError, TimeoutError, TimeoutExpired):
            self.writer.record_failure(source=source, window=window, at=datetime.now(UTC))
            return {
                "source": source, "status": "unavailable_or_invalid",
                "persisted": False, "next_step": SOURCE_SETUP[source],
            }
        return {
            **result,
            "next_step": (
                "Ask for a daily or workout analysis of the affected dates."
                if result.get("affected_dates") else "No changed records in this query window."
            ),
        }
