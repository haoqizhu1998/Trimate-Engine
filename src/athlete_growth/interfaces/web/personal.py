"""One local, read-only view of identity, device provenance and confirmed training history."""

from __future__ import annotations

import hashlib
import io
import json
import re
import sqlite3
import stat
import struct
import zipfile
import zlib
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import fitdecode

from athlete_growth.adapters.garmin_cn.connector import activity_detail_coverage
from athlete_growth.adapters.garmin_fit_context import MAX_FIT_BYTES
from athlete_growth.adapters.storage import SQLiteGrowthRepository
from athlete_growth.application.calibration import SportCalibrationService
from athlete_growth.application.ingest.query import ON_DEMAND_SOURCES
from athlete_growth.application.learn.decision import GrowthDecisionService
from athlete_growth.application.preferences import PREFERENCE_KIND, current_training_preferences
from athlete_growth.domain.automation import SyncRun
from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.interfaces.host.tools import SUPPORTED_SOURCES, _run_view
from athlete_growth.interfaces.web.records import _Snapshot, _snapshot

_DEVICES = {
    "garmin-cn": "佳明中国区", "garmin-global": "佳明国际区", "coros": "高驰 COROS",
    "suunto": "松拓 Suunto", "zepp": "华米 Zepp", "huawei-health": "华为运动健康",
    "apple-health": "苹果健康",
}
_SOURCES = {
    **_DEVICES, "file": "文件导入", "manual": "手动记录", "local": "本机档案",
    "other": "其他来源",
}
_KINDS = {
    "activity": "运动记录", "daily-summary": "每日摘要", "body-battery": "身体电量",
    "sleep": "睡眠", "hrv": "夜间 HRV", "heart-rate": "心率", "stress": "压力",
    "hrv-series": "HRV 序列", "heart-rate-series": "心率序列", "steps": "步数",
    "body-weight": "体重", "metric-series": "指标序列", "check-in": "体感签到",
    "body_status": "身体状态笔记", "context-event": "目标与偏好笔记", "goal": "训练目标",
    "training-plan": "训练计划", "plan-execution": "课次核对", "sport-calibration": "专项阈值",
    PREFERENCE_KIND: "训练偏好", "race-strategy": "赛事策略", "nutrition-plan": "补给方案",
    "recommendation-feedback": "建议反馈", "recovery-assessment": "复训评估",
}
_PREFS = ("focus_sport", "preferred_quality_weekday", "preferred_long_weekday",
          "key_session_pattern", "aerobic_mixing")
_MEMORY = ("note", "sport", "duration_min", "distance_m", "avg_hr", "avg_power_w", "rpe",
           "fatigue", "pain", "soreness", "stress", "sleep_hours", "illness", "pain_area")
_GARMIN = {"garmin-cn", "garmin-global"}


def _stamp(value: datetime | str | None, zone: ZoneInfo) -> str | None:
    if not value:
        return None
    dt = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    return dt.astimezone(zone).isoformat() if dt.tzinfo else None


def _only(data: dict, keys: tuple[str, ...]) -> dict:
    return {k: data[k] for k in keys if k in data and isinstance(data[k], (str, int, float))}


@dataclass
class _Span:
    count: int = 0
    first: str | None = None
    last: str | None = None

    def add(self, day: str) -> None:
        self.count += 1
        self.first = min(self.first or day, day)
        self.last = max(self.last or day, day)

    def fields(self) -> dict:
        return {"count": self.count, "first": self.first, "last": self.last}


def _source(raw: str) -> str:
    # File import labels are user-provided; never forward a path or account identifier.
    if raw in _SOURCES:
        return raw
    if re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,24}", raw) and not re.search(r"\d{5}", raw):
        return raw
    return "other"


def _inventory(store: _Snapshot) -> tuple[dict, dict[str, _Span]]:
    """Count one current row per category, one per distinct source on that row.

    No raw series, route coordinates, source IDs or superseded content leave SQLite.
    """
    total = _Span()
    archived = 0
    sources: dict[str, _Span] = defaultdict(_Span)
    kinds: dict[str, _Span] = defaultdict(_Span)
    origin: dict[str, dict[str, _Span]] = defaultdict(lambda: defaultdict(_Span))
    if "canonical_records" in store.tables:
        archived = store.db.execute(
            "SELECT COUNT(*) FROM canonical_records WHERE athlete_id=?", (store.owner,),
        ).fetchone()[0]
        rows = store.db.execute(
            """SELECT kind, occurred_at, evidence_json,
               CASE WHEN kind IN ('daily-summary','hrv','sleep','heart-rate','steps',
                                  'stress','body-battery') THEN data_json END AS summary
               FROM canonical_records WHERE athlete_id=? AND is_current=1""",
            (store.owner,),
        )
        for row in rows:
            kind = row["kind"].split(":", 1)[0]
            day = datetime.fromisoformat(row["occurred_at"]).astimezone(store.zone).date()
            if row["summary"]:
                day_value = json.loads(row["summary"]).get("calendar_date")
                if isinstance(day_value, str):
                    with suppress(ValueError):
                        day = date.fromisoformat(day_value)
            value = day.isoformat()
            total.add(value)
            kinds[kind].add(value)
            refs = {_source(item["source"]) for item in json.loads(row["evidence_json"])}
            for src in refs or {"local"}:
                origin[kind][src].add(value)
                sources[src].add(value)
    inventory = [
        {
            "kind": kind, "label": _KINDS.get(kind, kind), **span.fields(),
            "sources": [
                {"source": src, "label": _SOURCES.get(src, src), **part.fields()}
                for src, part in sorted(origin[kind].items(), key=lambda pair: -pair[1].count)
            ],
        }
        for kind, span in sorted(kinds.items(), key=lambda pair: -pair[1].count)
    ]
    return {
        "inventory": inventory, "total": total.count, "first": total.first, "last": total.last,
        "archive_total": archived, "retired_total": archived - total.count,
    }, sources


def _memory(store: _Snapshot, activities: list[CanonicalRecord]) -> list[dict]:
    """Mirror TrainingMemoryService's four kinds without its recent-only window or limit."""
    records = [
        *activities, *store.list_current(store.owner, kind="body_status"),
        *store.list_current(store.owner, kind="context-event"),
    ]
    result = []
    for r in sorted(records, key=lambda r: r.occurred_at, reverse=True):
        if r.kind == "context-event":
            kind = r.data.get("memory_type")
            if kind not in ("preference", "goal_note"):
                continue
        elif r.data.get("origin") == "manual":
            kind = r.kind
        else:
            continue
        result.append({"kind": kind, "occurred_at": _stamp(r.occurred_at, store.zone),
                       "fields": _only(r.data, _MEMORY)})
    return result


def _preferences(store: _Snapshot) -> tuple[dict, list[dict]]:
    saved = current_training_preferences(store, store.owner)
    history = []
    if "canonical_records" in store.tables:
        for r in store.db.execute(
            """SELECT occurred_at, data_json, is_current FROM canonical_records
               WHERE athlete_id=? AND kind=? ORDER BY created_at DESC, record_id DESC""",
            (store.owner, PREFERENCE_KIND),
        ):
            entry = json.loads(r["data_json"]).get("preferences")
            if isinstance(entry, dict):
                history.append({
                    "confirmed_at": _stamp(r["occurred_at"], store.zone),
                    "preferences": _only(entry, _PREFS), "current": bool(r["is_current"]),
                })
    settings = saved["preferences"]
    assert isinstance(settings, dict)
    result = {
        "source": saved["source"],
        "confirmed_at": _stamp(str(saved["confirmed_at"]), store.zone)
        if saved.get("confirmed_at") else None,
        "preferences": _only(settings, _PREFS),
    }
    return result, history


class _GrowthView(SQLiteGrowthRepository):
    """Reuse the product's interpretation without running migrations on first view."""

    def __init__(self, store: _Snapshot) -> None:
        self.records = store
        self._view = store
        self._feedback_ready = {"growth_decisions", "growth_feedback"} <= store.tables

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        yield self._view.db

    def recent_outcomes(self, athlete_id: str, since: datetime) -> list[dict[str, object]]:
        return super().recent_outcomes(athlete_id, since) if self._feedback_ready else []

    def active_adaptation(self, athlete_id: str) -> dict[str, object] | None:
        if "growth_adaptations" not in self._view.tables:
            return None
        return super().active_adaptation(athlete_id)

    def source_signature(self, athlete_id: str, now: datetime) -> str:
        if not self._feedback_ready or "canonical_records" not in self._view.tables:
            return ""
        return super().source_signature(athlete_id, now)


def _growth(store: _Snapshot) -> dict:
    report = GrowthDecisionService(
        store.owner, store, _GrowthView(store), timezone_name=store.zone.key,
        clock=lambda: store.now,
    ).growth_profile()
    result = _only(report, (
        "window_days", "saved_plan_count", "outcome_count", "completed_count",
        "objective_activity_days", "usual_samples", "easy_samples", "learning_status",
    ))
    result["confirmed_goals"] = [
        _only(goal.data, ("title", "goal_type", "deadline", "target_metric",
                          "target_value", "priority"))
        for goal in reversed(store.list_current(store.owner, kind="goal"))
        if goal.data.get("status", "active") == "active"
    ]
    for key in ("active_adaptation", "candidate_adaptation"):
        item = report.get(key)
        result[key] = None
        if isinstance(item, dict):
            result[key] = _only(item, (
                "preferred_option", "usual_samples", "usual_worse_samples", "easy_samples",
                "easy_not_worse_samples", "objective_activity_days", "requires_confirmation",
            ))
            if item.get("accepted_at"):
                result[key]["accepted_at"] = _stamp(item["accepted_at"], store.zone)
    return result


def _calibrations(store: _Snapshot) -> list[dict]:
    service = SportCalibrationService(store.owner, store)
    rows = []
    for sport in ("running", "cycling", "swimming"):
        item = service.get(sport)
        row = _only(item, (
            "sport", "status", "metric", "value", "tested_on", "age_days",
            "protocol", "confidence", "method_version",
        ))
        bands = item.get("reference_bands")
        row["reference_bands"] = {
            k: _only(bands[k], ("min", "max")) for k in ("easy", "steady", "threshold")
            if isinstance(bands.get(k), dict)
        } if isinstance(bands, dict) else None
        rows.append(row)
    return rows


def _model(value: object) -> str | None:
    """Allow short product names only. Do not display serial numbers or custom user names."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    if (not re.fullmatch(r"[\w .()®™+-]{2,64}", value)
            or re.search(r"\d{5}|[a-f0-9]{10}|serial|secret|token", value, re.I)
            or not any(c.isalpha() for c in value)):
        return None
    value = value.replace("_", " ")
    return re.sub(r"^fr *(?=\d)", "Forerunner ", value, flags=re.I)


def _named_model(fields: dict) -> str | None:
    for key in ("device_model", "deviceModel", "productName", "product_name",
                "deviceName", "device_name"):
        if model := _model(fields.get(key)):
            return model
    return None


def _fit_model(content: bytes) -> str | None:
    """Look only at the recording product, never a linked sensor or FIT serial number."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        files = [f for f in archive.infolist() if f.filename.lower().endswith(".fit")]
        if len(files) != 1 or files[0].file_size > MAX_FIT_BYTES:
            return None
        with archive.open(files[0]) as stream:
            head = stream.read(256 * 1024)
    with fitdecode.FitReader(io.BytesIO(head)) as reader:
        for index, message in enumerate(reader):
            if index >= 100:
                break
            if not isinstance(message, fitdecode.FitDataMessage):
                continue
            if message.name not in ("file_id", "device_info"):
                continue
            fields = {f.name: f.value for f in message.fields if f.name in (
                "product_name", "garmin_product", "product", "device_index",
            )}
            if message.name == "device_info" and fields.get("device_index") not in (0, "creator"):
                continue
            for key in ("product_name", "garmin_product", "product"):
                if name := _model(fields.get(key)):
                    return name
    return None


def _json_model(content: bytes) -> str | None:
    doc = json.loads(content)
    if not isinstance(doc, dict):
        return None
    sections = doc.get("_activity_sections")
    full = sections.get("activity") if isinstance(sections, dict) else None
    for part in (full, doc):
        if not isinstance(part, dict):
            continue
        for fields in (part, part.get("metadataDTO"), part.get("device")):
            if isinstance(fields, dict) and (value := _named_model(fields)):
                return value
    return None


@lru_cache(maxsize=256)
def _read_model(path: Path, revision: tuple[int, int, int]) -> str | None:
    """Cache just the name (or a miss). A removed/replaced source must invalidate it."""
    _, size, _ = revision
    with path.open("rb") as source:
        payload = source.read(size + 1)
    if len(payload) != size or hashlib.sha256(payload).hexdigest() != path.stem:
        return None
    return _fit_model(payload) if path.suffix == ".zip" else _json_model(payload)


def _evidence_model(path: Path) -> str | None:
    try:
        info = path.stat(follow_symlinks=False)
        if (not stat.S_ISREG(info.st_mode) or path.resolve() != path
                or not 0 < info.st_size <= MAX_FIT_BYTES):
            return None
        return _read_model(path, (info.st_ino, info.st_size, info.st_mtime_ns))
    except (OSError, ValueError, TypeError, OverflowError, RuntimeError, EOFError,
            zipfile.BadZipFile, fitdecode.FitError, struct.error, zlib.error):
        return None


def _samples(files: list[Path]) -> Iterator[Path]:
    # Probe a bounded selection when a product is not in the local FIT dictionary.
    # The full activity history still determines all counts and the date range.
    if files:
        for i in dict.fromkeys([len(files) - 1, 0, len(files) // 2, max(len(files) - 2, 0)]):
            yield files[i]


def _garmin_model(raw: Path, source: str, records: list[CanonicalRecord]) -> str | None:
    if source not in _GARMIN:
        return None
    fits, documents = [], []
    for record in records:
        digest = record.data.get("original_fit_zip_sha256")
        if isinstance(digest, str) and re.fullmatch("[0-9a-f]{64}", digest):
            fits.append(raw / source / "assets" / digest[:2] / f"{digest}.zip")
        for ref in record.evidence:
            if ref.source == source and ref.raw_hash:
                documents.append(raw / source / ref.raw_hash[:2] / f"{ref.raw_hash}.json")
    for path in (*_samples(fits), *_samples(documents)):
        if name := _evidence_model(path):
            return name
    return None


def _hardware(
    store: _Snapshot, source: str, activities: list[CanonicalRecord],
) -> list[dict]:
    # IDs are used exclusively for joining observations in memory. No hashes of IDs are
    # returned, since even a stable pseudonym would allow linking across exports.
    groups: dict[tuple[str, str], list[CanonicalRecord]] = defaultdict(list)
    # Anonymous records cannot safely inherit a name from any other recording.
    # Keep their unclassified group rather than sampling one and attributing it to all.
    anonymous_probes = 0
    for record in reversed(activities):
        key = record.data.get("device_id") or record.data.get("deviceId")
        if isinstance(key, (int, str)) and str(key).strip() not in {"", "0"}:
            group = ("id", str(key))
        else:
            model = _named_model(record.data)
            if not model and source in _GARMIN and anonymous_probes < 8:
                anonymous_probes += 1
                model = _garmin_model(store.layout.raw, source, [record])
            group = ("model", model) if model else ("unknown", "")
        groups[group].append(record)
    result = []
    for (kind, key), records in sorted(groups.items(), key=lambda pair: pair[1][-1].occurred_at):
        records.reverse()
        if kind == "id":
            name = next((name for r in reversed(records) if (name := _named_model(r.data))), None)
            name = name or _garmin_model(store.layout.raw, source, records)
        else:
            name = key or None
        number = len(result)
        order = chr(65 + number) if number < 26 else str(number + 1)
        result.append({
            "alias": f"设备 {order}" if kind == "id" else "同型号汇总" if name else "无设备标识",
            "model": name, "activities": len(records),
            "activity_ids": [r.record_id for r in records],
            "first": records[0].occurred_at.astimezone(store.zone).date().isoformat(),
            "last": records[-1].occurred_at.astimezone(store.zone).date().isoformat(),
        })
    return result


def _sync(store: _Snapshot, source: str) -> dict:
    owner = (store.owner, source)
    policy = run = query = None
    successes = []
    if "sync_subscriptions" in store.tables:
        row = store.db.execute(
            "SELECT enabled,interval_minutes,lookback_days,notification_mode,digest_hour_local,"
            "next_run_at FROM sync_subscriptions WHERE athlete_id=? AND source=?", owner,
        ).fetchone()
        if row:
            policy = {**dict(row), "enabled": bool(row["enabled"]),
                      "next_run_at": _stamp(row["next_run_at"], store.zone)}
    if "automation_sync_runs" in store.tables:
        row = store.db.execute(
            "SELECT status,started_at,completed_at,error,run_id,reason FROM automation_sync_runs "
            "WHERE athlete_id=? AND source=? ORDER BY started_at DESC,run_id DESC LIMIT 1", owner,
        ).fetchone()
        if row:
            completed = row["completed_at"]
            safe = _run_view(SyncRun(
                run_id=row["run_id"], athlete_id=store.owner, source=source, reason=row["reason"],
                status=row["status"], started_at=datetime.fromisoformat(row["started_at"]),
                completed_at=datetime.fromisoformat(completed) if completed else None,
                error=row["error"],
            ))
            run = {"status": row["status"], "started_at": _stamp(row["started_at"], store.zone),
                   "completed_at": _stamp(completed, store.zone),
                   "error_type": safe.get("error_class") if safe else None}
        success = store.db.execute(
            "SELECT MAX(completed_at) FROM automation_sync_runs "
            "WHERE athlete_id=? AND source=? AND status='completed'", owner,
        ).fetchone()[0]
        if success:
            successes.append(datetime.fromisoformat(success))
    if "device_query_status" in store.tables:
        row = store.db.execute(
            "SELECT summary_json,last_success_at FROM device_query_status "
            "WHERE athlete_id=? AND source=?", owner,
        ).fetchone()
        if row:
            payload = json.loads(row["summary_json"])
            query = _only(payload, ("status", "start_date", "end_date", "inserted", "updated",
                                    "duplicates", "queried_records", "persisted"))
            query["queried_at"] = _stamp(payload.get("queried_at"), store.zone)
            query["last_success_at"] = _stamp(row["last_success_at"], store.zone)
            if row["last_success_at"]:
                successes.append(datetime.fromisoformat(row["last_success_at"]))
    return {
        "policy": policy, "last_run": run, "last_query": query,
        "last_success_at": _stamp(max(successes, default=None), store.zone),
    }


def _devices(
    store: _Snapshot, sources: dict[str, _Span], activities: list[CanonicalRecord],
) -> list[dict]:
    devices = []
    labels = dict(_DEVICES)
    for src in sorted(sources):
        if src not in labels and src not in ("local", "manual"):
            labels[src] = _SOURCES.get(src, src)
    for source, label in labels.items():
        selected = [r for r in activities if any(_source(e.source) == source for e in r.evidence)]
        hardware = _hardware(store, source, selected)
        devices.append({
            "source": source, "label": label, **sources.get(source, _Span()).fields(),
            "activities": len(selected), "hardware": hardware,
            "models": sorted({item["model"] for item in hardware if item["model"]}),
            "background": source in SUPPORTED_SOURCES, "on_demand": source in ON_DEMAND_SOURCES,
            "coverage": activity_detail_coverage(selected, source=source)
            if source in _GARMIN else None,
            **_sync(store, source),
        })
    return sorted(devices, key=lambda d: (not d["count"], not d["policy"], -d["count"]))


def overview(home: Path) -> dict[str, Any]:
    with _snapshot(home) as store:
        row = store.db.execute(
            "SELECT display_name,unit_system,created_at FROM athlete_profiles WHERE athlete_id=?",
            (store.owner,),
        ).fetchone()
        inventory, sources = _inventory(store)
        prefs, history = _preferences(store)
        activities = store.list_current(store.owner, kind="activity")
        return {
            "profile": {
                "display_name": row["display_name"], "timezone": store.zone.key,
                "units": row["unit_system"], "created_at": _stamp(row["created_at"], store.zone),
            },
            "checked_at": _stamp(store.now, store.zone), **inventory,
            "preferences": prefs, "preference_history": history,
            "memory": _memory(store, activities),
            "calibrations": _calibrations(store), "growth": _growth(store),
            "devices": _devices(store, sources, activities),
        }
