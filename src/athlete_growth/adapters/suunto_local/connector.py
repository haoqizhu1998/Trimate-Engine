"""Query a user's suuntool session and normalize Suunto workouts for Trimate.

The external CLI owns sign-in. Only structured rows and verified FIT detail are
accepted; command output and account diagnostics are never logged or returned.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Protocol, cast
from zoneinfo import ZoneInfo

from athlete_growth.adapters.files import FileDataSource
from athlete_growth.domain.records import JsonValue
from athlete_growth.ports.data_source import (
    HealthStatus,
    RawSourceRecord,
    SourceCapabilities,
    SyncBatch,
    SyncWindow,
)

MAX_ROWS = 5000
MAX_NDJSON_BYTES = 32 * 1024 * 1024
MAX_FIT_BYTES = 32 * 1024 * 1024


class SuuntoGateway(Protocol):
    def workouts(self, since: date) -> list[dict[str, object]]: ...

    def fit(self, workout_key: str) -> dict[str, JsonValue] | None: ...


class SuuntoCliGateway:
    def __init__(self, executable: str | Path | None = None) -> None:
        self.executable = str(
            executable or os.environ.get("ATHLETE_GROWTH_SUUNTOOL_CLI") or "suuntool"
        )

    def _run(self, *args: str) -> None:
        if shutil.which(self.executable) is None:
            raise FileNotFoundError("suuntool is not installed or configured")
        result = subprocess.run(
            [self.executable, *args], capture_output=True, text=True,
            timeout=240, check=False,
        )
        if result.returncode:
            raise RuntimeError(f"suuntool query failed (exit {result.returncode})")

    def workouts(self, since: date) -> list[dict[str, object]]:
        with TemporaryDirectory(prefix="trimate-suunto-") as directory:
            target = Path(directory) / "workouts.ndjson"
            self._run("workouts", "list", "--since", since.isoformat(),
                      "--stream", "--output", str(target))
            if not target.is_file() or target.stat().st_size > MAX_NDJSON_BYTES:
                raise ValueError("suuntool workout list is absent or too large")
            out: list[dict[str, object]] = []
            for line in target.read_text(encoding="utf-8").splitlines():
                item = json.loads(line)
                if not isinstance(item, dict):
                    raise ValueError("suuntool returned a non-object workout")
                out.append(item)
                if len(out) > MAX_ROWS:
                    raise ValueError("suuntool workout list exceeds the safe row limit")
            return out

    def fit(self, workout_key: str) -> dict[str, JsonValue] | None:
        with TemporaryDirectory(prefix="trimate-suunto-fit-") as directory:
            target = Path(directory) / "workout.fit"
            try:
                self._run("workouts", "fit", workout_key, "--output", str(target))
            except RuntimeError:
                return None
            if not target.is_file() or target.stat().st_size > MAX_FIT_BYTES:
                return None
            try:
                batch = FileDataSource().read(target, source="suunto")
            except (OSError, ValueError, RuntimeError):
                return None
            if len(batch.records) != 1:
                return None
            return batch.records[0].canonical_payload or batch.records[0].payload


class SuuntoConnector:
    def __init__(
        self, *, timezone_name: str = "UTC", gateway: SuuntoGateway | None = None,
    ) -> None:
        self.timezone = ZoneInfo(timezone_name)
        self.gateway = gateway or SuuntoCliGateway()

    def capabilities(self) -> SourceCapabilities:
        return SourceCapabilities(
            source="suunto", region=None, kinds=("activity",),
            delivery_mode="poll", suggested_poll_minutes=120,
        )

    def healthcheck(self) -> HealthStatus:
        if isinstance(self.gateway, SuuntoCliGateway):
            ok = shutil.which(self.gateway.executable) is not None
            return HealthStatus(ok, "suuntool available" if ok else "suuntool unavailable")
        return HealthStatus(True, "Suunto test gateway available")

    def sync(self, window: SyncWindow, cursor: str | None) -> SyncBatch:
        if (window.end - window.start).days > 365:
            raise ValueError("Suunto query window must be at most 366 days")
        rows = self.gateway.workouts(window.start - timedelta(days=1))
        records: list[RawSourceRecord] = []
        seen: set[str] = set()
        for row in rows:
            key = row.get("key")
            start_ms = row.get("startTime")
            if not isinstance(key, str) or not key.strip():
                raise ValueError("Suunto workout lacks a stable key")
            if isinstance(start_ms, bool) or not isinstance(start_ms, (int, float)):
                raise ValueError("Suunto workout lacks its start time")
            occurred = datetime.fromtimestamp(float(start_ms) / 1000, UTC)
            if not window.start <= occurred.astimezone(self.timezone).date() <= window.end:
                continue
            if key in seen:
                continue
            seen.add(key)
            detail = self.gateway.fit(key)
            duration = _number(row.get("totalTime"))
            hr = row.get("hrdata")
            if not isinstance(hr, dict):
                hr = {}
            tss = row.get("tss")
            if not isinstance(tss, dict):
                tss = {}
            canonical: dict[str, object] = {
                "calendar_date": occurred.astimezone(self.timezone).date().isoformat(),
                "sport": f"suunto:{row.get('activityId')}",
                "suunto_activity_id": row.get("activityId"),
                "duration_min": duration / 60 if duration is not None else None,
                "distance_m": _number(row.get("totalDistance")),
                "elevation_gain_m": _number(row.get("totalAscent")),
                "elevation_loss_m": _number(row.get("totalDescent")),
                "avg_hr": _number(hr.get("avg")) or _number(hr.get("workoutAvgHR")),
                "max_hr": _number(hr.get("max")) or _number(hr.get("workoutMaxHR")),
                "training_load": _number(tss.get("trainingStressScore")),
                "detail_status": "partial",
                "detail_missing_sections": ["original_fit"],
            }
            if detail:
                canonical.update(detail)
                canonical["detail_status"] = "complete"
                canonical["detail_missing_sections"] = []
                canonical["calendar_date"] = occurred.astimezone(self.timezone).date().isoformat()
            records.append(RawSourceRecord(
                source="suunto", kind="activity", source_id=key,
                occurred_at=occurred, payload=cast(dict[str, JsonValue], row),
                canonical_payload=cast(dict[str, JsonValue], canonical),
            ))
        return SyncBatch(tuple(records), window.end.isoformat())

    def revoke(self) -> None:
        raise RuntimeError("Run suuntool logout locally; Trimate stores no Suunto credentials")


def _number(value: object) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
