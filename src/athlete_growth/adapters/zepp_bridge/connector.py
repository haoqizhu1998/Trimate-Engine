"""Poll a user's ZeppBridge library through its versioned CLI export contract.

ZeppBridge owns account authorization and its credential store. Trimate invokes
the local CLI, then stores a source-preserving projection in the private vault.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, date, datetime, time
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Protocol, cast
from zoneinfo import ZoneInfo

from athlete_growth.domain.records import JsonValue
from athlete_growth.ports.data_source import (
    HealthStatus,
    RawSourceRecord,
    SourceCapabilities,
    SyncBatch,
    SyncWindow,
)

SOURCE = "zepp"
MAX_EXPORT_BYTES = 64 * 1024 * 1024
EXPORT_TYPES = "workouts,sleep,heart_rate,hrv,hrv_rmssd,daily_activity,steps,weight"


class ZeppGateway(Protocol):
    def status(self) -> object: ...

    def sync(self) -> object: ...

    def export(self, start: date, end: date) -> object: ...


class ZeppCliGateway:
    def __init__(self, executable: str | Path | None = None) -> None:
        configured = executable or os.environ.get("ATHLETE_GROWTH_ZEPPBRIDGE_CLI")
        self.executable = str(configured or _discover_cli())

    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        if shutil.which(self.executable) is None:
            raise FileNotFoundError("ZeppBridge CLI is not installed or configured")
        return subprocess.run(
            [self.executable, *args], capture_output=True, text=True,
            timeout=240, check=False,
        )

    @staticmethod
    def _json(result: subprocess.CompletedProcess[str], action: str) -> object:
        if result.returncode:
            # ZeppBridge stderr may contain private account diagnostics.
            raise RuntimeError(f"ZeppBridge {action} failed (exit {result.returncode})")
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise ValueError(f"ZeppBridge {action} returned invalid JSON") from exc

    def status(self) -> object:
        return self._json(self._run("status", "--json"), "status")

    def sync(self) -> object:
        return self._json(self._run("sync", "--mode", "incremental", "--json"), "sync")

    def export(self, start: date, end: date) -> object:
        # A private temporary file bounds output size without writing credentials
        # or health data into the product repository.
        with TemporaryDirectory(prefix="trimate-zepp-") as directory:
            target = Path(directory) / "records.json"
            result = self._run(
                "export", "--from", start.isoformat(), "--to", end.isoformat(),
                "--format", "json", "--types", EXPORT_TYPES,
                "--detail", "full", "--out", str(target),
            )
            if result.returncode:
                raise RuntimeError(f"ZeppBridge export failed (exit {result.returncode})")
            if not target.is_file() or target.stat().st_size > MAX_EXPORT_BYTES:
                raise ValueError("ZeppBridge export is absent or exceeds the safe size limit")
            try:
                return json.loads(target.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise ValueError("ZeppBridge export returned invalid JSON") from exc


class ZeppBridgeConnector:
    def __init__(
        self, *, timezone_name: str = "UTC", gateway: ZeppGateway | None = None,
    ) -> None:
        self.timezone = ZoneInfo(timezone_name)
        self.gateway = gateway or ZeppCliGateway()

    def capabilities(self) -> SourceCapabilities:
        return SourceCapabilities(
            source=SOURCE, region=None,
            kinds=("activity", "sleep", "daily-summary", "steps", "body-weight",
                   "heart-rate-sample", "hrv-sample"),
            delivery_mode="poll", suggested_poll_minutes=120,
        )

    def healthcheck(self) -> HealthStatus:
        try:
            status = self.gateway.status()
            if not isinstance(status, dict):
                raise ValueError("invalid status")
            # A locally installed CLI can have an empty library and no account.
            # The actual sync is the definitive authorization check.
            return HealthStatus(True, "ZeppBridge CLI available; account sync unverified")
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
            return HealthStatus(False, "ZeppBridge CLI unavailable")

    def sync(self, window: SyncWindow, cursor: str | None) -> SyncBatch:
        if (window.end - window.start).days >= 366:
            raise ValueError("ZeppBridge export window is at most 366 days")
        report = self.gateway.sync()
        if not isinstance(report, dict):
            raise ValueError("ZeppBridge sync did not return a JSON report")
        if report.get("needsReauth") is True:
            raise RuntimeError("ZeppBridge account needs local reauthorization")
        exported = self.gateway.export(window.start, window.end)
        records = _records(exported, self.timezone)
        return SyncBatch(tuple(records), window.end.isoformat())

    def revoke(self) -> None:
        raise RuntimeError("Disconnect the account in ZeppBridge; Trimate holds no Zepp token")


def _records(document: object, zone: ZoneInfo) -> list[RawSourceRecord]:
    if not isinstance(document, dict):
        raise ValueError("ZeppBridge export root is not an object")
    version = document.get("records_version")
    if version != "zeppbridge.records.v2":
        raise ValueError("Unsupported ZeppBridge records contract")
    data = document.get("data")
    if not isinstance(data, dict):
        raise ValueError("ZeppBridge export has no data object")
    out: list[RawSourceRecord] = []
    for section in ("workouts", "sleep_sessions", "daily_metrics", "metric_samples"):
        rows = data.get(section, [])
        if not isinstance(rows, list):
            raise ValueError(f"ZeppBridge {section} is not an array")
        if section == "metric_samples":
            out.extend(_series_rows(rows, zone))
            continue
        for item in rows:
            if not isinstance(item, dict):
                raise ValueError(f"ZeppBridge {section} has a non-object row")
            converted = _row(section, item, zone)
            if converted is not None:
                out.append(converted)
    return out


def _row(section: str, item: dict[str, object], zone: ZoneInfo) -> RawSourceRecord | None:
    provenance = item.get("source")
    if provenance not in {"official", "advanced", "mixed", "imported"}:
        raise ValueError("ZeppBridge record has unknown provenance")
    payload = cast(dict[str, JsonValue], item)
    if section == "workouts":
        source_id = _text(item, "workout_id")
        occurred = _timestamp(item, "start_time")
        end = _timestamp(item, "end_time")
        sport = item.get("effective_type") or item.get("workout_type")
        duration = _number(item.get("moving_seconds"))
        if duration is None:
            duration = max((end - occurred).total_seconds(), 0)
        samples = item.get("samples")
        source_laps = item.get("laps")
        laps = [
            {
                "index": lap.get("index"),
                "distance_m": _number(lap.get("distance_m")),
                "duration_min": (
                    seconds / 60
                    if (seconds := _number(lap.get("duration_seconds"))) is not None
                    else None
                ),
                "avg_hr": _number(lap.get("avg_hr")),
                "max_hr": _number(lap.get("max_hr")),
                "avg_cadence_spm": _number(lap.get("avg_cadence_spm")),
            }
            for lap in source_laps if isinstance(lap, dict)
        ] if isinstance(source_laps, list) else []
        canonical = {
            "calendar_date": occurred.astimezone(zone).date().isoformat(),
            "sport": sport if isinstance(sport, str) else None,
            "duration_min": duration / 60,
            "distance_m": _number(item.get("distance_meters")),
            "avg_hr": _number(item.get("avg_hr")),
            "max_hr": _number(item.get("max_hr")),
            "training_load": _number(item.get("training_load")),
            "elevation_gain_m": _number(item.get("elevation_gain_m")),
            "avg_cadence_rpm": _number(item.get("avg_cadence_rpm")),
            "calories": _number(item.get("calories")),
            "laps": laps,
            "lap_count": len(laps),
            "lap_storage_complete": isinstance(source_laps, list),
            "derived_splits": item.get("splits") if isinstance(item.get("splits"), list) else [],
            "recorded_sample_count": len(samples) if isinstance(samples, list) else 0,
            "samples": samples if isinstance(samples, list) else [],
            "detail_status": "complete" if isinstance(samples, list) and samples else "partial",
            "detail_missing_sections": [] if isinstance(samples, list) and samples else ["samples"],
            "zepp_provider": provenance,
        }
        return _raw("activity", source_id, occurred, payload, canonical)
    if section == "sleep_sessions":
        source_id = _text(item, "sleep_id")
        occurred = _timestamp(item, "end_time")
        duration = _number(item.get("duration_minutes"))
        canonical = {
            "calendar_date": occurred.astimezone(zone).date().isoformat(),
            "sleep_seconds": duration * 60 if duration is not None else None,
            "sleep_score": _number(item.get("score")),
            "deep_minutes": _number(item.get("deep_minutes")),
            "light_minutes": _number(item.get("light_minutes")),
            "rem_minutes": _number(item.get("rem_minutes")),
            "awake_minutes": _number(item.get("awake_minutes")),
            "zepp_provider": provenance,
        }
        return _raw("sleep", source_id, occurred, payload, canonical)
    if section == "daily_metrics":
        day = date.fromisoformat(_text(item, "date"))
        metric = _text(item, "metric")
        value = _number(item.get("value"))
        if value is None:
            raise ValueError("ZeppBridge daily metric lacks value")
        occurred = datetime.combine(day, time(hour=12), zone)
        canonical: dict[str, object] = {
            "calendar_date": day.isoformat(), "zepp_provider": provenance,
        }
        if metric == "steps":
            kind, canonical["steps"] = "steps", value
        elif metric == "weight" and item.get("unit") == "kg":
            kind, canonical["weight_kg"] = "body-weight", value
        elif metric in {"resting_hr", "device_resting_hr"}:
            kind, canonical["resting_hr"] = "daily-summary", value
        else:
            kind, canonical["metric"] = "daily-metric", metric
            canonical["value"] = value
            canonical["unit"] = item.get("unit")
        return _raw(kind, f"{day}:{metric}", occurred, payload, canonical)
    return None


def _series_rows(rows: list[object], zone: ZoneInfo) -> list[RawSourceRecord]:
    grouped: dict[tuple[str, str], list[dict[str, object]]] = {}
    for raw in rows:
        if not isinstance(raw, dict):
            raise ValueError("ZeppBridge metric_samples has a non-object row")
        if raw.get("source") not in {"official", "advanced", "mixed", "imported"}:
            raise ValueError("ZeppBridge sample has unknown provenance")
        metric = _text(raw, "metric")
        occurred = _timestamp(raw, "timestamp")
        if _number(raw.get("value")) is None:
            raise ValueError("ZeppBridge metric sample lacks value")
        day = occurred.astimezone(zone).date().isoformat()
        grouped.setdefault((day, metric), []).append(raw)
    out: list[RawSourceRecord] = []
    for (day, metric), samples in grouped.items():
        samples.sort(key=lambda item: _text(item, "timestamp"))
        occurred = _timestamp(samples[-1], "timestamp")
        if metric.startswith("hrv"):
            kind = "hrv-series"
        elif metric == "heart_rate":
            kind = "heart-rate-series"
        else:
            kind = "metric-series"
        canonical = {
            "calendar_date": day, "metric": metric,
            "samples": samples, "sample_count": len(samples),
        }
        out.append(_raw(
            kind, f"{day}:{metric}", occurred,
            cast(dict[str, JsonValue], {"metric": metric, "samples": samples}),
            canonical,
        ))
    return out


def _raw(
    kind: str, source_id: str, occurred: datetime,
    payload: dict[str, JsonValue], canonical: dict[str, object],
) -> RawSourceRecord:
    return RawSourceRecord(
        source=SOURCE, kind=kind, source_id=source_id,
        occurred_at=occurred.astimezone(UTC), payload=payload,
        canonical_payload=cast(dict[str, JsonValue], canonical),
    )


def _text(row: dict[str, object], name: str) -> str:
    value = row.get(name)
    if isinstance(value, str) and value.strip():
        return value.strip()
    raise ValueError(f"ZeppBridge row lacks {name}")


def _timestamp(row: dict[str, object], name: str) -> datetime:
    parsed = datetime.fromisoformat(_text(row, name).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"ZeppBridge {name} has no timezone")
    return parsed


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _discover_cli() -> str:
    path = shutil.which("zeppbridge-cli")
    if path:
        return path
    home = Path.home()
    if sys.platform == "darwin":
        candidates = (
            Path("/Applications/ZeppBridge.app/Contents/MacOS/zeppbridge-cli"),
            home / "Applications/ZeppBridge.app/Contents/MacOS/zeppbridge-cli",
        )
    elif sys.platform == "win32":
        candidates = tuple(
            Path(folder) / "ZeppBridge/zeppbridge-cli.exe"
            for folder in (
                os.environ.get("LOCALAPPDATA", ""),
                os.environ.get("PROGRAMFILES", ""),
            ) if folder
        )
    else:
        candidates = (Path("/usr/bin/zeppbridge-cli"),)
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return "zeppbridge-cli"
