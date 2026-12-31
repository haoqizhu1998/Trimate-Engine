"""Deterministic seasonal outlook. No records are mutated or approved here."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from athlete_growth.domain.records import CanonicalRecord

from .season_basis import SPORTS, Baseline, Row, assess
from .season_workouts import entry, event_entry, workout

_DAY = timedelta(days=1)
_MAJOR = {"primary", "race"}
_PRIORITY = ("primary", "race", "check", "experience", "undecided")


def _event_date(event: Row) -> date:
    return date.fromisoformat(event["date"])


def _calendar(settings: Row, start: date) -> list[Row]:
    """Only accepted anchors reserve other days. Secondary reminders cannot mask a primary."""
    anchors: list[Row] = []
    for e in sorted(settings["events"], key=lambda e: (_PRIORITY.index(e["role"]), e["date"])):
        day = _event_date(e)
        if e["role"] == "undecided" or any(
            (day - start).days // 7 == (_event_date(a) - start).days // 7
            or abs((day - _event_date(a)).days) < (14 if a["role"] == "primary" else 7)
            for a in anchors
        ):
            continue
        anchors.append(e)
    return anchors


@dataclass(frozen=True)
class Phase:
    title: str
    factor: float
    reason: str
    keys: bool = False


def _phase(
    start: date,
    index: int,
    settings: Row,
    basis: Baseline,
    events: list[Row],
    anchor: date,
) -> Phase:
    end = start + 6 * _DAY
    if basis.blocked:
        return Phase("暂停", 0, "暂停训练，先复核健康状态。")
    if basis.ease and start <= anchor <= end:
        return Phase("提前恢复", 0.6, "近期负荷或体感提示需要先恢复，取消关键课。")
    nearby = [e for e in events if e["role"] in _MAJOR]
    if any(start <= _event_date(e) <= end for e in nearby):
        return Phase("比赛周", 0.6, "为比赛保留体力，取消长课与质量课，不用比赛目标倒推周量。")
    if any(0 < (_event_date(e) - end).days <= 7 for e in nearby):
        return Phase("赛前减量", 0.8, "保留熟悉的动作，缩短课时，不临时补长课。")
    if any(0 < (start - _event_date(e)).days <= 7 for e in nearby):
        return Phase("赛后恢复", 0.5, "先复核赛后疼痛、疲劳与恢复，视实际反应决定何时重启。")
    if any(start <= _event_date(e) <= end and e["role"] != "undecided" for e in events):
        return Phase("以赛代练", 0.7, "检验赛或体验赛替代本周关键课，给主赛留恢复时间。")
    if index % 4 == 3:
        return Phase("恢复与复核", 0.8, "核对本周期完成情况和体感，耐受证据不足就保持原量。")
    if settings["mode"] == "maintain":
        return Phase("基础维持", 1, "沿用熟悉的频次和轻松节奏，不主动加量。")
    if not basis.experienced:
        return Phase("建立规律", 1, "先观察短课后的反应，后续有连续记录再复核。")
    if any(7 < (_event_date(e) - end).days <= 42 for e in nearby):
        return Phase("专项准备", 1, "在现有时长内演练比赛节奏、装备和补给。", True)
    if index < 2:
        return Phase("有氧基础", 1, "用熟悉的有氧课维持规律，短段练节奏控制。", True)
    return Phase("能力提升", 1, "逐步练习稳定输出，同一周期内不追加强度和总量。", True)


def _reserve(
    days: list[date],
    settings: Row,
    today: date,
    basis: Baseline,
    events: list[Row],
    safety: str,
) -> dict[date, Row]:
    """Life constraints, calendar markers and recovery have priority over training."""
    reserved: dict[date, Row] = {}
    unsafe = settings["weather"] == "unsafe"
    for day in days:
        event = next((e for e in settings["events"] if _event_date(e) == day), None)
        reason = ""
        if day < today:
            reason = "已过日期，仅核对实际记录。"
        elif basis.blocked:
            reason = "暂停训练，先复核健康状态。"
        elif day.isoformat() in settings["blocked_dates"]:
            reason = "这天已设为不可训练。"
        elif day.weekday() not in settings["days"]:
            reason = "本日不在可练日内。"
        elif day == today and basis.recorded_today:
            reason = "已有实际活动，不重复排课。"
        elif unsafe and not (settings["indoor_bike"] and "cycling" in settings["sports"]):
            reason = "户外条件不安全，未确认可用的室内替代场地。"
        elif any(
            0 < (day - _event_date(e)).days <= (2 if e["role"] in _MAJOR else 1)
            for e in events
            if e["role"] != "undecided"
        ):
            reason = "赛后先复核实际完成情况与身体反应，不补漏课。"
        elif any((_event_date(e) - day).days == 1 for e in events):
            reason = "赛前留白，检查路线与装备，优先休息。"
        if event:
            if not reason and (
                event["role"] == "undecided"
                or unsafe
                or safety != "low"
                or basis.ease
                or not basis.experienced
            ):
                reason = "比赛意向、天气或训练状态待核对，仅保留赛事日期。"
            if not reason and event not in events:
                reason = "与优先赛事或恢复期冲突，取消额外刺激，仅保留日期。"
            if (
                not reason
                and event["sport"] not in basis.experienced
                and not (event["sport"] == "triathlon" and len(basis.experienced) == 3)
            ):
                reason = "缺少这项赛事的专项训练基础，仅提醒日期，需重新核对。"
            reserved[day] = event_entry(
                day,
                event,
                reason or "赛事替代本周关键课，赛后按实际反应复核。",
                reserve=not reason,
            )
        elif reason:
            reserved[day] = entry(day, reason)
    return reserved


def _pick(
    eligible: list[date],
    slots: int,
    settings: Row,
    basis: Baseline,
    last_key: date | None,
    keys: bool,
    quality: int,
) -> dict[date, str]:
    """Choose recovery-separated windows before allocating disciplines."""
    selected: dict[date, str] = {}
    usual = basis.habits["weekdays"]
    ranked = sorted(eligible, key=lambda d: usual.index(d.weekday()) if d.weekday() in usual else 7)

    def before_long(day: date) -> bool:
        tomorrow = day + _DAY
        return (
            tomorrow.weekday() == settings.get("long_day")
            and tomorrow.weekday() in settings["days"]
            and tomorrow.isoformat() not in settings["blocked_dates"]
        )

    windows = [
        d for d in ranked if (last_key is None or (d - last_key).days > 1) and not before_long(d)
    ]
    for kind, allowed in (("long", keys), ("quality", quality)):
        if not allowed or not windows or len(selected) >= slots:
            continue
        preferred = settings.get(f"{kind}_day")
        if preferred is None:
            chosen = windows[-1] if kind == "long" else windows[0]
        else:
            chosen = next((d for d in windows if d.weekday() == preferred), None)
        if chosen:
            selected[chosen] = kind
            windows = [d for d in windows if abs((d - chosen).days) > 1]
    if quality >= 2 and len(selected) == 1 and "quality" in selected.values() and windows:
        first = next(iter(selected))
        second = max(windows, key=lambda d: abs((d - first).days))
        selected[second] = "quality"
    key_days = set(selected)
    for d in sorted(ranked, key=lambda d: d + _DAY in key_days or d - _DAY in key_days):
        if len(selected) >= slots:
            break
        if d not in selected:
            selected[d] = (
                "recovery"
                if before_long(d)
                or d + _DAY in key_days
                or d - _DAY in key_days
                or d - _DAY == last_key
                else "aerobic"
            )
    return selected


def _distribute(
    picked: dict[date, str],
    settings: Row,
    basis: Baseline,
    index: int,
    tri: bool,
    phase: Phase,
) -> dict[date, tuple[str, str]]:
    focus, sports = settings["focus"], settings["sports"]
    if settings["weather"] == "unsafe":
        return {d: ("cycling", "recovery") for d in picked}
    others = [s for s in sports if s != focus]
    if others:
        offset = index % len(others)
        others = others[offset:] + others[:offset]
    order = [focus, *others]
    if len(picked) == 1:
        # A single weekly opening cannot train all disciplines. Rotate across weeks.
        return {d: (sports[index % len(sports)], "aerobic") for d in picked}
    proven = [s for s in order if s in basis.experienced]
    counts: Counter[str] = Counter()
    result = {}

    def preference(sport: str) -> float:
        history = basis.habits["sport_counts"].get(sport, 0)
        return counts[sport] / (max(1, history) * (1.3 if sport == focus else 1))

    for day, kind in picked.items():
        if kind == "long":
            sport = "cycling" if tri and "cycling" in proven else proven[0]
            if (
                "quality" in picked.values()
                and len(proven) > 1
                and (
                    len(picked) <= len(order)
                    or basis.sport_budgets[proven[0]] < basis.cap(proven[0], long=True) + 25
                )
            ):
                sport = max(proven[1:], key=lambda s: basis.cap(s, long=True))
            if (
                tri
                and phase.title == "专项准备"
                and index % 2 == 0
                and {"cycling", "running"} <= set(proven)
                and settings["weather"] == "normal"
            ):
                kind, sport = "brick", "cycling"
        elif kind == "quality":
            sport = min(proven, key=preference) if counts[proven[0]] else proven[0]
        else:
            sport = min(order, key=preference)
        if kind == "brick" and len(picked) < len(order):
            counts["running"] += 1
        counts[sport] += 1
        result[day] = (sport, kind)
    return result


def _week(
    start: date,
    index: int,
    settings: Row,
    today: date,
    safety: str,
    basis: Baseline,
    calibrations: Row,
    events: list[Row],
    last_key: date | None,
) -> tuple[Row, date | None]:
    days = [start + n * _DAY for n in range(7)]
    sessions = _reserve(days, settings, today, basis, events, safety)
    eligible = [d for d in days if d not in sessions]
    phase = _phase(
        start, index, settings, basis, events, max(today, date.fromisoformat(settings["start"]))
    )
    status = (
        "history"
        if days[-1] < today
        else "current_week_draft"
        if start <= today
        else "forecast_only"
    )
    # Repeating a forecast cannot spend the same evidence as several successive increases.
    increment = (
        min(30, round(basis.volume * 0.08))
        if (basis.can_progress and index >= 4 and phase.keys and settings["weather"] == "normal")
        else 0
    )
    weather = settings["weather"]
    scale = {"hot": 0.7, "unsafe": 0.5}.get(weather, 1)
    ceiling = int((basis.volume + increment) * phase.factor * scale)
    actual = [a for a in basis.recent if a.day in days]
    left = max(0, ceiling - sum(a.minutes for a in actual))
    if weather == "unsafe" and not eligible:
        ceiling = 0
    races = sum(s["kind"] == "race" for s in sessions.values())
    slots = max(0, min(len(eligible), left // 10, basis.frequency - len(actual) - races))
    actual_keys = sum(a.effort == "quality" or a.minutes >= 90 for a in actual)
    keys = bool(
        phase.keys
        and basis.experienced
        and safety in {"low", "unknown"}
        and (safety == "low" or status == "forecast_only")
        and weather in {"normal", "cold"}
        and actual_keys < 2
        and not basis.ease
        and not races
        and left >= 40
    )
    quality = basis.quality_limit if keys and not actual_keys and slots >= 3 else 0
    if slots < 5:
        quality = min(1, quality)
    picked = _pick(eligible, slots, settings, basis, last_key, keys, quality)
    limit = sum(kind == "quality" for kind in picked.values()) if safety == "low" else 0
    cap = min(basis.quality_minutes, left // 10) if limit else 0
    remaining = dict(basis.sport_budgets)
    if increment:
        remaining[settings["focus"]] += increment
    for observed in actual:
        if observed.sport in remaining:
            remaining[observed.sport] -= observed.minutes
    tri = any(
        e["sport"] == "triathlon" and e["role"] in _MAJOR and _event_date(e) >= start
        for e in events
    )
    planned = _distribute(picked, settings, basis, index, tri, phase)
    weights = {"long": 1.6, "brick": 1.6, "quality": 1, "aerobic": 1, "recovery": 0.5}
    remaining_weight = sum(weights[k] for _, k in planned.values())
    for d, (sport, kind) in planned.items():
        weight = weights[kind]
        duration = min(
            remaining[sport],
            int(left * weight / remaining_weight),
            basis.cap(sport, long=kind in {"long", "brick"}),
        )
        remaining_weight -= weight
        pending = None
        if safety == "unknown" and kind in {"quality", "long", "brick"}:
            pending = kind
            kind = "aerobic"
        if safety != "low" or not basis.experienced or not phase.keys and phase.factor < 1:
            duration = min(duration, 30)
        if kind == "recovery":
            duration = min(duration, 20)
        if kind == "brick" and remaining["running"] < min(10, duration // 5, basis.cap("running")):
            kind = "long"
        if kind in {"long", "brick"} and duration < 40:
            kind = "aerobic"
        if duration < 10:
            continue
        reason = {
            "long": "以近期同项目长课为上限，练习低强度下的后程稳定。",
            "quality": "把本周跨项目强度预算留给这一课，保持组间动作一致。",
            "brick": "用一次骑跑转换替代长骑，跑段计入同一课时。",
            "aerobic": f"维持{SPORTS[sport]}规律，给关键课和恢复留余地。",
            "recovery": "关键课前后缩短课时，避免连续累积疲劳。",
        }[kind]
        if pending:
            reason = "仅标出未来窗口，需复核恢复和新活动后再决定是否替换轻松课。"
        share = cap // max(1, limit)
        if not any(a.sport == sport and a.effort == "quality" for a in basis.recent):
            share = min(share, 6)
        sessions[d] = workout(
            d,
            sport,
            kind,
            duration,
            reason,
            basis=basis,
            settings=settings,
            calibrations=calibrations,
            index=index,
            quality_cap=share,
            pending=pending,
        )
        left -= duration
        run = sessions[d].get("run_min", 0)
        if run:
            remaining["running"] -= run
        remaining[sport] -= duration - run
    for d in days:
        if d not in sessions:
            sessions[d] = entry(d, "保留休息日，按近期训练频次和可用时长留白。")
        if sessions[d]["kind"] in {"quality", "long", "brick", "race"}:
            last_key = d
    frequency = basis.habits["weekly_sessions_28d"]
    reason = phase.reason + (
        f"近四周每周通常练 {frequency} 次，" if frequency else "近期记录不足，"
    )
    reason += f"本周各项训练合计上限 {ceiling} 分钟，含已完成活动，赛事另计。"
    if limit:
        reason += f"各项合计至多 {limit} 次质量课，主段共不超过 {cap} 分钟。"
    if increment:
        reason += "已有多次可控反馈，仅预留一次小幅增量，复核后再决定。"
    if status == "forecast_only":
        reason += "仅作展望，需结合新记录和恢复重新确认。"
    return {
        "index": index + 1,
        "start": start.isoformat(),
        "status": status,
        "phase": phase.title,
        "reason": reason,
        "sessions": [sessions[d] for d in days],
        "weekly_ceiling_min": ceiling,
        "quality_limit": limit,
        "quality_ceiling_min": cap,
    }, last_key


def build_season(
    settings: dict[str, Any],
    activities: list[CanonicalRecord],
    *,
    today: date,
    zone: ZoneInfo,
    safety: str,
    calibrations: Row,
    load: Row,
    progress: Row,
    feedback: list[Row],
) -> Row:
    """Produce draft/forecast rows only. Callers validate scope and own all confirmations."""
    start = date.fromisoformat(settings["start"])
    events = _calendar(settings, start)
    basis = assess(
        settings,
        activities,
        today=today,
        zone=zone,
        safety=safety,
        load=load,
        progress=progress,
        feedback=feedback,
    )
    warnings = list(basis.warnings)
    if any(calibrations.get(s, {}).get("status") != "current" for s in settings["sports"]):
        warnings.append("缺少有效专项校准的项目按体感执行。距离为估计，以时长和体感为上限。")
    if any(
        _event_date(e).isoformat() in settings["blocked_dates"]
        or _event_date(e).weekday() not in settings["days"]
        for e in events
    ):
        warnings.append("部分赛事与休息日冲突，只留日期提醒，请核对可练日。")
    if len(settings["sports"]) > basis.frequency:
        warnings.append("近期频次不足以每周覆盖全部项目，将轮换分项，不叠加训练。")
    warnings.append("周期和周量上限是可复核的规划假设，未来各周仅作展望。")
    weeks = []
    last_key = max(
        (a.day for a in basis.recent if a.effort == "quality" or a.minutes >= 90), default=None
    )
    for i in range(settings["weeks"]):
        week, last_key = _week(
            start + timedelta(weeks=i),
            i,
            settings,
            today,
            safety,
            basis,
            calibrations,
            events,
            last_key,
        )
        weeks.append(week)
    return {"weeks": weeks, "warnings": warnings, "habits": basis.habits, "blocked": basis.blocked}
