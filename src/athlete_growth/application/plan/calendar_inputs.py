"""Season preferences and event accounting, independent of fitness clearance."""

from __future__ import annotations

import math
from collections import Counter
from datetime import date, timedelta
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

from athlete_growth.application.performance.metrics import metric_value
from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.domain.sports import normalize_sport

Data = dict[str, Any]
SPORTS = ("running", "swimming", "cycling")
LABEL = {"running": "跑步", "swimming": "游泳", "cycling": "骑行", "triathlon": "铁三"}
SPLITS = ("swimming", "t1", "cycling", "t2", "running")


class SeasonError(ValueError):
    """Only curated messages from the season domain may be displayed."""


def number(value: object, maximum: float) -> float:
    if (
        type(value) not in (int, float)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or not 0 < value <= maximum
    ):
        raise SeasonError("数值超出范围")
    return float(value)


def text(value: object, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise SeasonError("请检查文字内容")
    return value.strip()


def defaults(
    activities: list[CanonicalRecord],
    today: date,
    zone: ZoneInfo,
    preferences: Data,
) -> Data:
    history = [
        (normalize_sport(a.data.get("sport")), a.occurred_at.astimezone(zone).date())
        for a in activities
        if not a.quality_flags and 0 <= (today - a.occurred_at.astimezone(zone).date()).days < 42
    ]
    sports = Counter(s for s, _ in history if s in SPORTS)
    selected = [s for s, _ in sports.most_common()] or ["running"]
    focus = preferences.get("focus_sport") or selected[0]
    if focus not in selected:
        selected.append(focus)
    days = Counter(d.weekday() for s, d in set(history) if s in selected)
    frequent = sorted(day for day, count in days.items() if count >= 2)
    return {
        "start": today.isoformat(),
        "weeks": 16,
        "mode": "maintain",
        "focus": focus,
        "sports": selected,
        "days": frequent or sorted(days) or [1, 3, 6],
        "quality_day": preferences.get("preferred_quality_weekday"),
        "long_day": preferences.get("preferred_long_weekday"),
        "quality_limit": None,
        "weather": "normal",
        "auto_ease": False,
        "indoor_bike": False,
        "events": [],
        "blocked_dates": [],
    }


def _event(event: Data) -> Data:
    if not isinstance(event, dict) or set(event) - {
        "date",
        "name",
        "role",
        "sport",
        "distance_km",
        "target_min",
        "prior_min",
        "splits",
    }:
        raise SeasonError("赛事字段无效")
    if (
        event["role"] not in ("primary", "race", "check", "experience", "undecided")
        or event["sport"] not in LABEL
    ):
        raise SeasonError("请检查赛事类型")
    row = {
        **event,
        "date": date.fromisoformat(event["date"]).isoformat(),
        "name": text(event["name"], 100),
    }
    for k in ("distance_km", "target_min", "prior_min"):
        row[k] = number(event[k], 10000) if event.get(k) is not None else None
    splits = event.get("splits", {})
    if not isinstance(splits, dict) or set(splits) - set(SPLITS):
        raise SeasonError("分项无效")
    row["splits"] = {k: number(v, 10000) for k, v in splits.items() if v is not None}
    if row["sport"] != "triathlon" and row["splits"]:
        raise SeasonError("分项只用于铁三")
    return row


def validate_settings(raw: Data, default: Data, today: date, *, existing: bool) -> Data:
    if not isinstance(raw, dict) or set(raw) - set(default):
        raise SeasonError("设置字段无效")
    cfg = {**default, **raw}
    start = date.fromisoformat(cfg["start"])
    if (
        start < today
        and (not existing or cfg["start"] != default["start"])
        or start > today + timedelta(days=366)
        or type(cfg["weeks"]) is not int
        or not 1 <= cfg["weeks"] <= 52
    ):
        raise SeasonError("请检查开始日期和周数")
    for key in ("sports", "days", "events", "blocked_dates"):
        if not isinstance(cfg[key], list):
            raise SeasonError("请检查训练日期和项目")
    if not cfg["sports"] or any(s not in SPORTS for s in cfg["sports"]):
        raise SeasonError("请至少选择一项运动")
    if cfg["focus"] not in cfg["sports"] or cfg["mode"] not in ("build", "race", "maintain"):
        raise SeasonError("训练重点或阶段无效")
    if cfg["weather"] not in ("normal", "cold", "hot", "unsafe"):
        raise SeasonError("天气无效")
    for key in ("auto_ease", "indoor_bike"):
        if type(cfg[key]) is not bool:
            raise SeasonError("设置需要布尔值")
    if not cfg["days"] or any(type(d) is not int or d not in range(7) for d in cfg["days"]):
        raise SeasonError("请检查可训练日")
    for key in ("quality_day", "long_day", "quality_limit"):
        if cfg[key] is not None and (
            type(cfg[key]) is not int or cfg[key] not in range(4 if key == "quality_limit" else 7)
        ):
            raise SeasonError("请检查关键课偏好")
    cfg["days"] = sorted(set(cfg["days"]))
    cfg["sports"] = list(dict.fromkeys(cfg["sports"]))
    cfg["start"] = start.isoformat()
    cfg["blocked_dates"] = sorted({date.fromisoformat(d).isoformat() for d in cfg["blocked_dates"]})
    events = sorted((_event(e) for e in cfg["events"]), key=lambda e: e["date"])
    if (
        len(events) > 52
        or len({e["date"] for e in events}) != len(events)
        or sum(e["role"] == "primary" for e in events) > 1
    ):
        raise SeasonError("同一天只安排一场赛事，每个周期只选一个最重要的主赛")
    cfg["events"] = events
    return cfg


def _weights(distance: float, activities: list[CanonicalRecord]) -> tuple[dict[str, float], int]:
    # Arithmetic scenario only. Ratios never set training power or a threshold.
    if distance <= 32:
        lengths = (0.75, 20.0, 5.0)
    elif distance <= 75:
        lengths = (1.5, 40.0, 10.0)
    elif distance < 170:
        lengths = (1.9, 90.0, 21.1)
    else:
        lengths = (3.8, 180.0, 42.2)
    weights = {"t1": 4.0, "t2": 3.0}
    supported = 0
    for sport, km, fallback in zip(
        ("swimming", "cycling", "running"),
        lengths,
        (20.0, 2.0, 5.0),
        strict=True,
    ):
        paces = []
        for a in activities:
            if a.quality_flags or normalize_sport(a.data.get("sport")) != sport:
                continue
            minutes = metric_value(a.data, "duration_min")
            meters = metric_value(a.data, "distance_m")
            if minutes and meters and minutes >= 10:
                paces.append(1000 * minutes / meters)
        if len(paces) >= 3:
            supported += 1
        weights[sport] = km * (median(paces) if len(paces) >= 3 else fallback)
    return weights, supported


def event_analysis(event: Data, activities: list[CanonicalRecord], today: date) -> Data:
    goal = event.get("target_min")
    prior = event.get("prior_min")
    fixed = event.get("splits", {})
    proposed = dict(fixed)
    notes: list[str] = []
    gap = None
    if prior and goal and prior > goal:
        delta = round(prior - goal, 2)
        days = (date.fromisoformat(event["date"]) - today).days
        notes.append(f"目标比参考成绩快 {delta:g} 分钟。")
        if delta / prior >= 0.1 or days < 28:
            notes.append("挑战较大。保留你的目标，按当前基础安排训练。")
        notes.append("需核对赛道和条件，不据此预测完赛时间。")
    if event["sport"] == "triathlon":
        total = sum(fixed.values())
        missing = [s for s in SPLITS if s not in fixed]
        if not missing:
            notes.append(f"含两次换项共 {total:g} 分钟。")
            if goal:
                gap = round(total - goal, 2)
                if gap:
                    notes.append(f"与目标相差 {abs(gap):g} 分钟，保留你填写的分项。")
        elif goal and total >= goal:
            notes.append("固定分项已用完总时间，无法分配其余项目。请核对。")
        elif goal and event.get("distance_km"):
            weights, count = _weights(event["distance_km"], activities)
            rest = goal - total
            denominator = sum(weights[s] for s in missing)
            for key in missing[:-1]:
                proposed[key] = round(rest * weights[key] / denominator, 2)
            proposed[missing[-1]] = round(goal - sum(proposed.values()), 2)
            if any(proposed[k] <= 0 for k in missing):
                proposed = dict(fixed)
                notes.append("剩余时间不足，请核对。")
            else:
                notes.append(
                    f"按常见赛距示意分配，{count} 项采用近期训练节奏，其余用样例比例。"
                    "仅作时间预算，换项、地形和骑跑衔接需另行核对。"
                )
        elif missing:
            notes.append("填写总时间与赛距，或补全五段时间，即可核对。")
    return {
        **event,
        "description": "".join(notes) or "按参赛目的纳入训练周期。",
        "suggested_splits": proposed,
        "gap_min": gap,
    }
