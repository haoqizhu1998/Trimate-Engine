"""Read a locally authorized Huawei Health MCP and ingest structured results.

The third-party server owns browser sign-in and credentials. Trimate accepts
only its bounded JSON tool results from a loopback endpoint.
"""

from __future__ import annotations

import json
import os
import urllib.request
from datetime import UTC, date, datetime, time, timedelta
from typing import Protocol, cast
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from athlete_growth.domain.records import JsonValue
from athlete_growth.ports.data_source import (
    HealthStatus,
    RawSourceRecord,
    SourceCapabilities,
    SyncBatch,
    SyncWindow,
)

MAX_RESPONSE_BYTES = 256_000
EMPTY_RESPONSES = {
    "За период нет данных активности", "За период нет данных",
    "За период тренировок нет", "За период взвешиваний нет",
}


class HuaweiGateway(Protocol):
    def call(self, tool: str, arguments: dict[str, object]) -> object: ...


class HuaweiLocalMcpGateway:
    def __init__(self, endpoint: str | None = None) -> None:
        self.endpoint = endpoint or os.environ.get(
            "ATHLETE_GROWTH_HUAWEI_MCP_URL", "http://127.0.0.1:8000/mcp"
        )
        parsed = urlsplit(self.endpoint)
        if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("Huawei MCP must use a loopback HTTP endpoint")
        if parsed.path != "/mcp" or parsed.username or parsed.password or parsed.query:
            raise ValueError("Huawei MCP endpoint must be a local /mcp URL")

    def _post(self, method: str, params: dict[str, object], request_id: int) -> object:
        body = json.dumps({
            "jsonrpc": "2.0", "id": request_id, "method": method, "params": params,
        }).encode("utf-8")
        request = urllib.request.Request(
            self.endpoint, data=body, method="POST",
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
                "MCP-Protocol-Version": "2025-06-18",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=45) as response:  # noqa: S310
                raw = response.read(MAX_RESPONSE_BYTES + 1)
        except (OSError, TimeoutError) as exc:
            raise RuntimeError("Huawei local MCP is unavailable") from exc
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError("Huawei MCP response exceeds the safe size limit")
        try:
            document = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError("Huawei MCP returned a non-JSON response") from exc
        if not isinstance(document, dict) or document.get("id") != request_id:
            raise ValueError("Huawei MCP returned an invalid JSON-RPC response")
        if "error" in document:
            raise RuntimeError(f"Huawei MCP {method} reported an error")
        return document.get("result")

    def call(self, tool: str, arguments: dict[str, object]) -> object:
        # FastMCP's stateless HTTP mode accepts a fresh handshake per request.
        self._post("initialize", {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "Trimate", "version": "0.1"},
        }, 1)
        result = self._post("tools/call", {"name": tool, "arguments": arguments}, 2)
        if not isinstance(result, dict) or result.get("isError") is True:
            raise RuntimeError(f"Huawei MCP {tool} reported an error")
        content = result.get("content")
        if not isinstance(content, list) or not content or not isinstance(content[0], dict):
            raise ValueError("Huawei MCP tool returned no structured content")
        value = content[0].get("text")
        if not isinstance(value, str):
            raise ValueError("Huawei MCP tool returned no text")
        if value in EMPTY_RESPONSES:
            return []
        try:
            return json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError("Huawei MCP tool returned prose instead of JSON") from exc


class HuaweiMcpConnector:
    def __init__(
        self, *, timezone_name: str = "Asia/Shanghai", gateway: HuaweiGateway | None = None,
    ) -> None:
        self.timezone = ZoneInfo(timezone_name)
        self.gateway = gateway or HuaweiLocalMcpGateway()

    def capabilities(self) -> SourceCapabilities:
        return SourceCapabilities(
            source="huawei-health", region="cn",
            kinds=("activity", "sleep", "hrv", "heart-rate", "steps", "body-weight"),
            delivery_mode="poll", suggested_poll_minutes=120,
        )

    def healthcheck(self) -> HealthStatus:
        try:
            result = self.gateway.call("get_login_status", {})
            ok = isinstance(result, dict) and result.get("logged_in") is True
            return HealthStatus(ok, "Huawei account authorized" if ok else "Huawei login needed")
        except (OSError, RuntimeError, ValueError):
            return HealthStatus(False, "Huawei local MCP unavailable")

    def sync(self, window: SyncWindow, cursor: str | None) -> SyncBatch:
        if (window.end - window.start).days > 365:
            raise ValueError("Huawei query window must be at most 366 days")
        records: list[RawSourceRecord] = []
        args: dict[str, object] = {
            "start_date": window.start.isoformat(), "end_date": window.end.isoformat(),
        }
        records.extend(self._workouts(window))
        for row in _rows(self.gateway.call("get_daily_health", args), "daily health"):
            records.extend(self._health(row))
        for row in _rows(self.gateway.call("get_daily_activity", args), "daily activity"):
            records.extend(self._activity_day(row))
        body = self.gateway.call("get_body_composition", args)
        if isinstance(body, list) and not body:
            measurements: list[dict[str, object]] = []
        elif isinstance(body, dict):
            measurements = _rows(body.get("measurements"), "body measurements")
        else:
            raise ValueError("Huawei body composition response is invalid")
        for measurement in measurements:
            occurred = _local_time(_text(measurement, "time"), self.timezone)
            weight = _number(measurement.get("weight_kg"))
            if weight is None:
                continue
            records.append(_raw(
                "body-weight", occurred.isoformat(), occurred, measurement,
                {"calendar_date": occurred.date().isoformat(), "weight_kg": weight,
                 "body_fat_pct": _number(measurement.get("body_fat_pct")),
                 "bmi": _number(measurement.get("bmi"))},
            ))
        return SyncBatch(tuple(records), window.end.isoformat())

    def _workouts(self, window: SyncWindow) -> list[RawSourceRecord]:
        out: list[RawSourceRecord] = []
        day = window.start
        while day <= window.end:
            end = min(day + timedelta(days=61), window.end)
            rows = _rows(self.gateway.call("get_workouts", {
                "start_date": day.isoformat(), "end_date": end.isoformat(),
                "min_minutes": 0,
            }), "workouts")
            for row in rows:
                occurred = _local_time(_text(row, "start"), self.timezone)
                sport = _text(row, "sport")
                canonical = {
                    "calendar_date": occurred.date().isoformat(),
                    "sport": sport,
                    "duration_min": _number(row.get("duration_min")),
                    "distance_m": (
                        distance * 1000
                        if (distance := _number(row.get("distance_km"))) is not None
                        else None
                    ),
                    "steps": _number(row.get("steps")),
                    "calories": _number(row.get("kcal")),
                    "detail_status": "partial",
                    "detail_missing_sections": ["laps", "heart_rate_series", "route"],
                }
                out.append(_raw("activity", f"{occurred.isoformat()}:{sport}",
                                occurred, row, canonical))
            day = end + timedelta(days=1)
        return out

    def _health(self, row: dict[str, object]) -> list[RawSourceRecord]:
        day = date.fromisoformat(_text(row, "date"))
        occurred = datetime.combine(day, time(hour=12), self.timezone)
        records: list[RawSourceRecord] = []
        sleep = row.get("sleep")
        if isinstance(sleep, dict):
            duration = _number(sleep.get("total_min"))
            if duration is not None:
                records.append(_raw("sleep", day.isoformat(), occurred, sleep, {
                    "calendar_date": day.isoformat(), "sleep_seconds": duration * 60,
                    "sleep_score": _number(sleep.get("score")),
                    "deep_minutes": _number(sleep.get("deep_min")),
                    "light_minutes": _number(sleep.get("light_min")),
                    "rem_minutes": _number(sleep.get("rem_min")),
                }))
            hrv = _number(sleep.get("hrv_ms"))
            if hrv is not None and 0 < hrv <= 500:
                records.append(_raw("hrv", day.isoformat(), occurred, sleep, {
                    "calendar_date": day.isoformat(), "hrv": hrv,
                    "last_night_avg_ms": hrv,
                }))
        heart = row.get("heart_rate")
        if isinstance(heart, dict):
            records.append(_raw("heart-rate", day.isoformat(), occurred, heart, {
                "calendar_date": day.isoformat(),
                "resting_hr": _number(heart.get("resting")),
                "min_hr": _number(heart.get("min")),
                "max_hr": _number(heart.get("max")),
            }))
        stress = row.get("stress")
        if isinstance(stress, dict):
            records.append(_raw("stress", day.isoformat(), occurred, stress, {
                "calendar_date": day.isoformat(),
                "average_stress": _number(stress.get("avg")),
                "max_stress": _number(stress.get("max")),
            }))
        return records

    def _activity_day(self, row: dict[str, object]) -> list[RawSourceRecord]:
        day = date.fromisoformat(_text(row, "date"))
        occurred = datetime.combine(day, time(hour=12), self.timezone)
        return [_raw("daily-summary", day.isoformat(), occurred, row, {
            "calendar_date": day.isoformat(),
            "steps": _number(row.get("steps")),
            "distance_m": (
                distance * 1000
                if (distance := _number(row.get("distance_km"))) is not None else None
            ),
            "active_minutes": _number(row.get("active_min")),
            "calories": _number(row.get("kcal")),
        })]

    def revoke(self) -> None:
        raise RuntimeError("Disconnect in Huawei MCP locally; Trimate stores no Huawei token")


def _rows(value: object, label: str) -> list[dict[str, object]]:
    if not isinstance(value, list) or len(value) > 5000:
        raise ValueError(f"Huawei {label} response is not a bounded array")
    if not all(isinstance(item, dict) for item in value):
        raise ValueError(f"Huawei {label} contains a non-object row")
    return cast(list[dict[str, object]], value)


def _local_time(value: str, zone: ZoneInfo) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.replace(tzinfo=zone) if parsed.tzinfo is None else parsed.astimezone(zone)


def _text(row: dict[str, object], key: str) -> str:
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Huawei row lacks {key}")
    return value.strip()


def _number(value: object) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _raw(
    kind: str, source_id: str, occurred: datetime,
    payload: dict[str, object], canonical: dict[str, object],
) -> RawSourceRecord:
    return RawSourceRecord(
        source="huawei-health", kind=kind, source_id=source_id,
        occurred_at=occurred.astimezone(UTC),
        payload=cast(dict[str, JsonValue], payload),
        canonical_payload=cast(dict[str, JsonValue], canonical),
    )
