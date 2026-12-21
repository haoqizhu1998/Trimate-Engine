"""Read-only recovery series, active goals and confirmed training schedules."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from athlete_growth.application.analyze.load import comparable_load_window
from athlete_growth.application.report import ReportService
from athlete_growth.application.report.hrv import overnight_hrv_context
from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.domain.sports import normalize_sport
from athlete_growth.interfaces.web.records import _number, _Snapshot, _snapshot

_DAY = timedelta(days=1)
_STATUS = ("completed", "partial", "skipped", "substituted")


def _date(value: object) -> date | None:
    try:
        return date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _trends(store: _Snapshot, today: date) -> dict[str, Any]:
    first = today - 89 * _DAY

    def midnight(day: date) -> datetime:
        return datetime.combine(day, time.min, store.zone).astimezone(UTC)

    def recent(kind: str, extra_days: int = 0) -> list[CanonicalRecord]:
        return store.list_current(
            store.owner, kind=kind, start=midnight(first - extra_days * _DAY),
        )

    # Match the daily report: a dedicated sleep observation takes precedence over
    # a summary, including nights whose record is timestamped at sleep onset.
    summaries: dict[date, dict[str, Any]] = {}
    for record in recent("daily-summary"):
        day = record.occurred_at.astimezone(store.zone).date()
        summaries.setdefault(day, {}).update(record.data)
    sleep: dict[date, float] = {}
    for record in sorted(recent("sleep", 1), key=lambda r: (r.occurred_at, r.record_id)):
        local = record.occurred_at.astimezone(store.zone).date()
        raw = record.data.get("calendar_date")
        night = _date(raw) if raw else local
        if isinstance(record.data.get("sleep_seconds", record.data.get("sleep_hours")), bool):
            continue
        seconds = ReportService._sleep_duration_seconds(record)
        if night and abs(local - night) <= _DAY and seconds is not None:
            sleep[night] = seconds

    # Choose one HRV source and one load method for the entire chart. Older
    # measurements from a different device family must not form a continuous line.
    hrv = recent("hrv", 27)
    activities = recent("activity", 6)
    load_method = comparable_load_window(
        activities, as_of=store.now, acute_start=midnight(today - 6 * _DAY),
    ).method
    context = overnight_hrv_context(hrv, on=today, timezone=store.zone)
    source = None
    days: list[dict[str, Any]] = []
    for offset in range(90):
        day = today - offset * _DAY
        summary = summaries.get(day, {})
        seconds = sleep.get(day, _number(summary.get("sleep_seconds")))
        if seconds is None:
            hours = _number(summary.get("sleep_hours"))
            seconds = hours * 3600 if hours is not None else None
        resting = _number(summary.get("resting_hr"))
        window = overnight_hrv_context(hrv, on=day, timezone=store.zone)
        if source is None and window["source"] is not None:
            source = window["source"]
            hrv = [
                record for record in hrv
                if (record.evidence[0].source if record.evidence else "unknown") == source
            ]
        same_night = window["is_current_night"] and window["source"] == source
        start = midnight(day - 6 * _DAY)
        end = midnight(day + _DAY) - timedelta(microseconds=1)
        week = [r for r in activities if start <= r.occurred_at <= end]
        load = comparable_load_window(week, as_of=end, acute_start=start)
        complete = load.method == load_method and load.comparable_count == len(week)
        days.append({
            "date": day.isoformat(),
            "sleep_min": round(seconds / 60) if seconds and seconds <= 86400 else None,
            "hrv_ms": window["latest_night_ms"] if same_night else None,
            "resting_hr": resting or None,
            "load_7d": load.acute if complete else None,
        })
    return {
        "days": list(reversed(days)),
        "hrv": {key: context[key] for key in (
            "recent_7d_mean_ms", "recent_7d_nights", "prior_21d_mean_ms", "prior_21d_nights",
        )},
        "load_method": (
            "session_rpe" if load_method == "session_rpe" else
            "unknown" if load_method == "unattributed:training_load" else
            "device" if load_method else None
        ),
    }


def _goals(store: _Snapshot, today: date) -> dict[str, dict[str, Any]]:
    result = {}
    for record in store.list_current(store.owner, kind="goal"):
        data = record.data
        key = _text(data.get("goal_id"))
        title = _text(data.get("title"))
        if not key or not title or data.get("status", "active") != "active":
            continue
        deadline = _date(data.get("deadline"))
        priority = data.get("priority")
        kind = data.get("goal_type")
        target = data.get("target_value")
        result[key] = {
            "title": title,
            "goal_type": kind if kind in ("sport", "race", "body") else None,
            "priority": priority if type(priority) is int and 1 <= priority <= 5 else None,
            "deadline": deadline.isoformat() if deadline else None,
            "days_left": (deadline - today).days if deadline else None,
            "target_metric": _text(data.get("target_metric")),
            "target_value": (
                target if isinstance(target, (float, int))
                and not isinstance(target, bool) and math.isfinite(target) else None
            ),
        }
    return result


def _feedback(store: _Snapshot, plan: str, session: str) -> dict[str, Any]:
    if not plan or not session:
        return {}
    matches = store.list_current(store.owner, kind=f"plan-execution:{plan}:{session}")
    if len(matches) != 1:
        return {}
    data = matches[0].data
    if (data.get("plan_id") != plan or data.get("session_id") != session
            or data.get("status") not in _STATUS):
        return {}
    return {
        "status": data["status"],
        **{key: value for key in ("rpe", "pain_after")
           if type(value := data.get(key)) is int and 0 <= value <= 10},
    }


def _schedule(
    store: _Snapshot, today: date, goals: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    latest: dict[str, CanonicalRecord] = {}

    def rank(record: CanonicalRecord) -> tuple[float, datetime]:
        return _number(record.data.get("version")) or 0, record.created_at

    for record in store.list_current(store.owner, kind="training-plan"):
        key = _text(record.data.get("goal_id"))
        if record.data.get("status") != "approved" or not key:
            continue
        if key not in latest or rank(record) > rank(latest[key]):
            latest[key] = record
    rows = []
    for key, record in latest.items():
        sessions = record.data.get("sessions")
        if not isinstance(sessions, list):
            continue
        plan = _text(record.data.get("plan_id"))
        for item in sessions:
            if not isinstance(item, dict) or item.get("status") in ("draft", "cancelled"):
                continue
            day = _date(item.get("session_date"))
            if day is None or abs((day - today).days) > 13:
                continue
            category = item.get("session_type")
            intensity = item.get("intensity")
            rows.append({
                "date": day.isoformat(), "sport": normalize_sport(item.get("sport")),
                "session_order": _number(item.get("session_order")) or 1,
                "session_type": category if category in (
                    "aerobic", "quality", "long", "recovery", "brick",
                ) else None,
                "intensity": intensity if intensity in ("easy", "quality") else None,
                "duration_min": _number(item.get("duration_min")),
                "distance_m": _number(item.get("distance_m")),
                "goal_title": goals.get(key, {}).get("title"),
                **_feedback(store, plan, _text(item.get("session_id"))),
            })
    return sorted(rows, key=lambda row: (row["date"], row["session_order"]))


def overview(home: Path) -> dict[str, Any]:
    """One database snapshot for the chart, goals and schedule, with no AI calls."""
    with _snapshot(home) as store:
        today = store.now.astimezone(store.zone).date()
        goals = _goals(store, today)
        return {
            "date": today.isoformat(), **_trends(store, today),
            "goals": sorted(goals.values(), key=lambda g: g["priority"] or 6),
            "sessions": _schedule(store, today, goals),
        }
