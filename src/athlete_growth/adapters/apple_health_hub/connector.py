"""Read a user-owned HealthKit bridge database and write Trimate records.

The iPhone app must already have HealthKit permission and deliver to the
user's local health-hub receiver. This adapter never opens HealthKit itself.
"""

from __future__ import annotations

import os
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import cast
from urllib.parse import quote
from zoneinfo import ZoneInfo

from athlete_growth.domain.records import JsonValue
from athlete_growth.ports.data_source import (
    HealthStatus,
    RawSourceRecord,
    SourceCapabilities,
    SyncBatch,
    SyncWindow,
)

PATH_FILE = "apple-health-hub-path"
SAMPLE_TYPES = (
    "HKQuantityTypeIdentifierBodyMass",
    "HKQuantityTypeIdentifierRestingHeartRate",
    "HKQuantityTypeIdentifierHeartRateVariabilitySDNN",
    "HKQuantityTypeIdentifierHeartRate",
    "HKQuantityTypeIdentifierStepCount",
    "HKCategoryTypeIdentifierSleepAnalysis",
)
ASLEEP_STATES = {1, 3, 4, 5}
MAX_ROWS = 200_000


def configure_health_hub(home: Path, database_file: Path) -> dict[str, object]:
    database = database_file.expanduser().resolve(strict=True)
    if not database.is_file() or database.name != "health.sqlite":
        raise ValueError("Select the health-hub data/health.sqlite database")
    connector = AppleHealthHubConnector(home=home, database_file=database)
    if not connector.healthcheck().ok:
        raise ValueError("Health-hub SQLite schema is unavailable")
    integration = home / "integrations"
    integration.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = integration / PATH_FILE
    temporary = integration / f".{PATH_FILE}.tmp"
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(str(database))
    os.replace(temporary, target)
    return {"source": "apple-health", "connected": True}


class AppleHealthHubConnector:
    def __init__(
        self, *, home: Path, timezone_name: str = "UTC",
        database_file: Path | None = None,
    ) -> None:
        self.home = home
        self.timezone = ZoneInfo(timezone_name)
        self.database_file = database_file

    def capabilities(self) -> SourceCapabilities:
        return SourceCapabilities(
            source="apple-health", region=None,
            kinds=("activity", "sleep", "body-weight", "heart-rate",
                   "hrv-sample", "heart-rate-series", "steps-sample"),
            delivery_mode="poll", suggested_poll_minutes=60,
        )

    def _path(self) -> Path:
        configured = self.database_file or os.environ.get("ATHLETE_GROWTH_HEALTH_HUB_DB")
        if configured is None:
            path_file = self.home / "integrations" / PATH_FILE
            if path_file.is_file() and not path_file.is_symlink():
                configured = path_file.read_text(encoding="utf-8").strip()
        if not configured:
            raise FileNotFoundError("Apple Health hub is not configured locally")
        path = Path(configured).expanduser()
        if not path.is_file():
            raise FileNotFoundError("Apple Health hub database is unavailable")
        return path

    def _connect(self) -> sqlite3.Connection:
        path = self._path()
        connection = sqlite3.connect(f"file:{quote(str(path.resolve()))}?mode=ro", uri=True)
        connection.row_factory = sqlite3.Row
        return connection

    def healthcheck(self) -> HealthStatus:
        try:
            with closing(self._connect()) as connection:
                names = {row[0] for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )}
                ok = {"samples", "workouts", "sync_state"}.issubset(names)
                return HealthStatus(ok, "HealthKit hub available" if ok else "hub schema mismatch")
        except (OSError, sqlite3.Error, FileNotFoundError):
            return HealthStatus(False, "Apple Health hub unavailable")

    def sync(self, window: SyncWindow, cursor: str | None) -> SyncBatch:
        if (window.end - window.start).days > 365:
            raise ValueError("Apple Health query window must be at most 366 days")
        lower = (window.start - timedelta(days=1)).isoformat()
        upper = (window.end + timedelta(days=2)).isoformat()
        with closing(self._connect()) as connection:
            workout_rows = connection.execute(
                "SELECT uuid, source, kind, start_ts, duration_min, distance_km, kcal "
                "FROM workouts WHERE start_ts >= ? AND start_ts < ? AND source = 'healthkit' "
                "ORDER BY start_ts LIMIT ?",
                (lower, upper, MAX_ROWS + 1),
            ).fetchall()
            placeholders = ",".join("?" for _ in SAMPLE_TYPES)
            sample_rows = connection.execute(
                "SELECT uuid, type, value, unit, start_ts, end_ts, source_name "
                f"FROM samples WHERE type IN ({placeholders}) "
                "AND start_ts >= ? AND start_ts < ? ORDER BY start_ts LIMIT ?",
                (*SAMPLE_TYPES, lower, upper, MAX_ROWS + 1),
            ).fetchall()
        if len(workout_rows) > MAX_ROWS or len(sample_rows) > MAX_ROWS:
            raise ValueError("Apple Health hub query exceeds the safe row limit")
        records: list[RawSourceRecord] = []
        for row in workout_rows:
            start = _stamp(row["start_ts"])
            if not window.start <= start.astimezone(self.timezone).date() <= window.end:
                continue
            if not row["uuid"]:
                continue
            payload = dict(row)
            duration = _number(row["duration_min"])
            distance = _number(row["distance_km"])
            records.append(_raw("activity", str(row["uuid"]), start, payload, {
                "calendar_date": start.astimezone(self.timezone).date().isoformat(),
                "sport": row["kind"], "duration_min": duration,
                "distance_m": distance * 1000 if distance is not None else None,
                "calories": _number(row["kcal"]),
                "detail_status": "partial",
                "detail_missing_sections": ["laps", "route", "workout_samples"],
            }))
        sleep: dict[tuple[str, str], list[tuple[datetime, datetime, dict[str, object]]]] = (
            defaultdict(list)
        )
        heart: dict[str, list[dict[str, object]]] = defaultdict(list)
        for row in sample_rows:
            item = dict(row)
            start, end = _stamp(row["start_ts"]), _stamp(row["end_ts"])
            day = start.astimezone(self.timezone).date().isoformat()
            if row["type"] == "HKCategoryTypeIdentifierSleepAnalysis":
                if int(row["value"] or -1) in ASLEEP_STATES and end > start:
                    wake_day = end.astimezone(self.timezone).date().isoformat()
                    if window.start <= date.fromisoformat(wake_day) <= window.end:
                        sleep[(wake_day, str(row["source_name"] or "unknown"))].append(
                            (start, end, item)
                        )
                continue
            if not window.start <= date.fromisoformat(day) <= window.end:
                continue
            value = _number(row["value"])
            if value is None or not row["uuid"]:
                continue
            if row["type"] == "HKQuantityTypeIdentifierHeartRate":
                heart[day].append(item)
                continue
            mapping = {
                "HKQuantityTypeIdentifierBodyMass": ("body-weight", "weight_kg", "kg"),
                "HKQuantityTypeIdentifierRestingHeartRate": (
                    "heart-rate", "resting_hr", "count/min"
                ),
                "HKQuantityTypeIdentifierHeartRateVariabilitySDNN": (
                    "hrv-sample", "sdnn_ms", "ms"
                ),
                "HKQuantityTypeIdentifierStepCount": ("steps-sample", "steps", "count"),
            }
            match = mapping.get(row["type"])
            if match is None or row["unit"] != match[2]:
                continue
            records.append(_raw(match[0], str(row["uuid"]), start, item, {
                "calendar_date": day, match[1]: value,
                "device_source": row["source_name"],
                **({"interval_end": end.isoformat()} if match[0] == "steps-sample" else {}),
            }))
        for day, samples in heart.items():
            samples.sort(key=lambda item: str(item["start_ts"]))
            occurred = _stamp(str(samples[-1]["start_ts"]))
            records.append(_raw(
                "heart-rate-series", day, occurred,
                {"samples": samples},
                {"calendar_date": day, "samples": samples, "sample_count": len(samples)},
            ))
        # Pick one recording source per waking day, so overlapping phone/watch
        # stages cannot double-count sleep. Prefer the source with most asleep time.
        by_day: dict[str, tuple[float, datetime, list[dict[str, object]]]] = {}
        for (day, _source), intervals in sleep.items():
            merged = _merge([(start, end) for start, end, _ in intervals])
            seconds = sum((end - start).total_seconds() for start, end in merged)
            latest = max(end for _, end in merged)
            previous = by_day.get(day)
            if seconds > 0 and (previous is None or seconds > previous[0]):
                by_day[day] = (seconds, latest, [item for _, _, item in intervals])
        for day, (seconds, latest, items) in by_day.items():
            records.append(_raw("sleep", day, latest, {"intervals": items}, {
                "calendar_date": day, "sleep_seconds": seconds,
                "sleep_source": "health-hub",
            }))
        return SyncBatch(tuple(records), window.end.isoformat())

    def revoke(self) -> None:
        target = self.home / "integrations" / PATH_FILE
        target.unlink(missing_ok=True)


def _stamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("HealthKit sample timestamp lacks timezone")
    return parsed


def _merge(intervals: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    merged: list[tuple[datetime, datetime]] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            previous_start, previous_end = merged[-1]
            merged[-1] = (previous_start, max(previous_end, end))
        else:
            merged.append((start, end))
    return merged


def _number(value: object) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _raw(
    kind: str, source_id: str, occurred: datetime,
    payload: dict[str, object], canonical: dict[str, object],
) -> RawSourceRecord:
    return RawSourceRecord(
        source="apple-health", kind=kind, source_id=source_id,
        occurred_at=occurred.astimezone(UTC),
        payload=cast(dict[str, JsonValue], payload),
        canonical_payload=cast(dict[str, JsonValue], canonical),
    )
