"""Profile-local observation history. Keep providers and metric definitions separate."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from athlete_growth.application.report import ReportService
from athlete_growth.interfaces.web.personal import _source
from athlete_growth.interfaces.web.records import _number, _snapshot

_FIELDS = {
    "daily-summary": ("steps", "resting_hr", "average_stress", "body_battery"),
    "sleep": (),
    "steps": ("steps",),
    "stress": ("average_stress", "max_stress"),
    "body-battery": ("body_battery",),
    "heart-rate": ("resting_hr", "min_hr", "max_hr"),
    "body-weight": ("weight_kg",),
    "hrv": ("last_night_avg_ms", "weekly_avg_ms", "hrv"),
    "check-in": ("mood", "pain", "soreness", "fatigue", "motivation", "rpe", "work_stress"),
}


def observations(home: Path) -> dict[str, Any]:
    """Each measurement is shown once per source/day with its originating record type."""
    with _snapshot(home) as store:
        today = store.now.astimezone(store.zone).date()
        rows: dict[tuple[str, str], dict[str, Any]] = {}
        checkins: list[dict[str, Any]] = []
        for kind, fields in _FIELDS.items():
            records = store.list_current(store.owner, kind=kind)
            for record in sorted(records, key=lambda r: (r.occurred_at, r.created_at, r.record_id)):
                local = record.occurred_at.astimezone(store.zone)
                day = local.date()
                data = record.data
                stamp = data.get("calendar_date")
                if isinstance(stamp, str):
                    try:
                        reported = date.fromisoformat(stamp)
                    except ValueError:
                        continue
                    if abs((reported - day).days) > 1:
                        continue
                    day = reported
                if day > today:
                    continue
                source = _source(record.evidence[0].source) if record.evidence else "local"
                values: dict[str, Any] = {}
                if kind == "check-in":
                    context = data.get("context")
                    if isinstance(context, dict):
                        data = {**context, **data}
                    for field in ("illness", "travel", "alcohol"):
                        if isinstance(data.get(field), bool):
                            values[field] = data[field]
                for field in fields:
                    value = _number(data.get(field))
                    if value is None:
                        continue
                    if field in ("min_hr", "max_hr", "resting_hr", "weight_kg") and not value:
                        continue
                    if field in ("last_night_avg_ms", "weekly_avg_ms", "hrv"):
                        if not 0 < value <= 500:
                            continue
                        # Older HRV imports did not identify the measurement window.
                        if field == "hrv" and "last_night_avg_ms" in values:
                            continue
                    values[field] = value
                if kind == "sleep":
                    seconds = ReportService._sleep_duration_seconds(record)
                    if seconds is not None and 0 < seconds <= 86400:
                        values["sleep_minutes"] = round(seconds / 60, 2)
                if kind == "daily-summary":
                    seconds = _number(data.get("sleep_seconds"))
                    if seconds is None and (hours := _number(data.get("sleep_hours"))) is not None:
                        seconds = hours * 3600
                    if seconds is not None and 0 < seconds <= 86400:
                        values["sleep_minutes"] = round(seconds / 60, 2)
                if kind == "check-in":
                    checkins.append({"at": local.isoformat(), "values": values})
                    continue
                key = (day.isoformat(), source)
                row = rows.setdefault(key, {
                    "day": key[0], "source": source, "values": {}, "origin": {}, "flagged": {},
                    "observations": [],
                })
                row["observations"].append({
                    "kind": kind, "values": values, "flagged": bool(record.quality_flags),
                })
                # Prefer a nonempty dedicated observation over a duplicate daily summary.
                for field, value in values.items():
                    row["values"][field] = value
                    row["origin"][field] = kind
                    row["flagged"][field] = bool(record.quality_flags)
        return {
            "days": [rows[key] for key in sorted(rows, reverse=True)],
            "checkins": list(reversed(checkins)),
            "through": today.isoformat(),
        }
