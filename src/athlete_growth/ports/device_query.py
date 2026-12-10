"""Persistence boundary for an on-demand device query."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from athlete_growth.ports.data_source import SyncBatch, SyncWindow


class DeviceQueryWriter(Protocol):
    def persist(
        self, batch: SyncBatch, *, source: str, window: SyncWindow, at: datetime,
    ) -> dict[str, object]: ...

    def record_failure(self, *, source: str, window: SyncWindow, at: datetime) -> None: ...
