"""Render conditional workouts from the shared week budget, not a goal finish time."""

from __future__ import annotations

from datetime import date, timedelta
from math import ceil

from .season_basis import SPORTS, Baseline, Row


def entry(day: date, reason: str) -> Row:
    return {
        "id": f"day-{day}",
        "date": day.isoformat(),
        "sport": "rest",
        "kind": "rest",
        "title": "休息",
        "distance_m": None,
        "duration_min": None,
        "detail": "今天留空，不补课。",
        "effort": "休息，留意疲劳和疼痛。",
        "reason": reason,
        "locked": False,
    }


def event_entry(day: date, event: Row, reason: str, *, reserve: bool) -> Row:
    row = entry(day, reason)
    if not reserve:
        return {**row, "title": f"{event['name']} · 仅提醒"}
    role = {
        "primary": "主赛",
        "race": "比赛",
        "check": "检验赛",
        "experience": "体验赛",
    }[event["role"]]
    detail = {
        "primary": "沿用已演练的节奏与补给，赛前再次核对身体和赛道条件。",
        "race": "按已验证的节奏执行，天气或状态变化时下调目标。",
        "check": "只检验主目标所需的稳态输出和补给，记录后程体感，不冲成绩。",
        "experience": "轻松熟悉赛道和装备，疲劳时提前结束，保留主赛训练节奏。",
    }[event["role"]]
    return {
        **row,
        "kind": "race",
        "title": f"{role} · {event['name']}",
        "sport": event["sport"],
        "distance_m": round(event["distance_km"] * 1000) if event.get("distance_km") else None,
        "detail": f"赛事占位，需单独确认参赛策略。{detail}",
        "effort": "全程留有余力，出现不适立即停止。",
    }


def _pace(minutes: float) -> str:
    m, s = divmod(round(minutes * 60), 60)
    return f"{m}:{s:02d}"


def _reference(day: date, sport: str, band: str, calibration: Row) -> tuple[str, Row]:
    if (
        calibration.get("sport") != sport
        or calibration.get("status") != "current"
        or not calibration.get("tested_on")
        or calibration.get("protocol") == "user_estimate"
    ):
        return "", {}
    tested = date.fromisoformat(calibration["tested_on"])
    bounds = (calibration.get("reference_bands") or {}).get(band)
    if not bounds or not 0 <= (day - tested).days <= 120:
        return "", {}
    lo, hi = bounds["min"], bounds["max"]
    if sport == "cycling":
        target = f"功率参考 {round(lo)}–{round(hi)} W"
    else:
        unit = "公里" if sport == "running" else "100米"
        target = f"配速参考 {_pace(lo)}–{_pace(hi)}/{unit}"
    return f"{target}，体感偏高就放慢。", {
        "record_id": calibration.get("record_id"),
        "method": calibration.get("method_version"),
        "protocol": calibration.get("protocol"),
        "confidence": calibration.get("confidence"),
        "valid_until": (tested + timedelta(days=120)).isoformat(),
        "band": band,
    }


def _distance(basis: Baseline, sport: str, duration: int, calibration: Row) -> int | None:
    if sport == "cycling":
        return None
    pace = basis.pace(sport)
    easy = (calibration.get("reference_bands") or {}).get("easy")
    if easy:
        slow = (1000 if sport == "running" else 100) / easy["max"]
        pace = min(pace or slow, slow)
    maximum = 400 if sport == "running" else 120
    if not pace or not 0 < pace <= maximum:
        return None
    step = 100 if sport == "running" else 25
    return int(duration * pace // step) * step or None


def _intervals(
    minutes: int, cap: int, index: int, sport: str, cold: bool, meters: int | None
) -> Row:
    # All work, warmup, float and cooldown fit one duration. Reserve full minutes for work.
    warmup = 12 if cold else 8
    work, pause, target, label = ((2, 2, 5, "短间歇"), (3, 2, 3, "稳态分段"), (1, 1, 8, "变速"))[
        index % 3
    ]
    if sport == "swimming":
        pause = 1
    available = minutes - warmup - 5
    repeat = None
    if meters:
        step = 100 if sport == "running" else 25
        repeat = step * (4, 6, 2)[index % 3]
        while repeat > 0:
            estimate = ceil(repeat * minutes / meters)
            if estimate * 2 <= cap and estimate * 2 + pause <= available:
                work = estimate
                break
            repeat -= step
    reps = min(target, cap // work, (available + pause) // (work + pause))
    if reps < 2:
        return {}
    after = minutes - warmup - work * reps - pause * (reps - 1)
    finish = f"轻松有氧 {after - 8} 分钟，放松 8 分钟" if after >= 14 else f"放松 {after} 分钟"
    recover = {"running": "慢跑或走", "cycling": "轻踩", "swimming": "池边休息"}[sport]
    unit = f"{repeat} 米" if repeat else f"{work} 分钟"
    return {
        "title": SPORTS[sport] + label,
        "reps": reps,
        "quality_min": reps * work,
        **({"repeat_m": repeat} if repeat else {}),
        "detail": f"热身 {warmup} 分钟，{reps} 组 × {unit}稳态，"
        f"组间{recover} {pause} 分钟，{finish}。"
        "超出总时长或动作变形就取消剩余组。",
        "effort": "主段 RPE 4–5/10，可说短句，结束时还能再做一组。",
    }


def workout(
    day: date,
    sport: str,
    kind: str,
    minutes: int,
    reason: str,
    *,
    basis: Baseline,
    settings: Row,
    calibrations: Row,
    index: int,
    quality_cap: int,
    pending: str | None = None,
) -> Row:
    weather = settings["weather"]
    row = {**entry(day, reason), "sport": sport, "duration_min": minutes}
    if kind == "brick":
        run = min(10, minutes // 5, basis.cap("running"))
        return {
            **row,
            "sport": "triathlon",
            "kind": "brick",
            "title": "骑跑转换",
            "run_min": run,
            "detail": f"轻骑 {minutes - run} 分钟，含热身。换鞋后轻跑 {run} 分钟，"
            "先稳住步幅和呼吸，练习已试过的补给。腿沉就取消跑段。",
            "effort": "两段均为 RPE 2–3/10，全程能完整说话。",
        }
    band = "steady" if kind == "quality" else "easy"
    reference, provenance = _reference(day, sport, band, calibrations.get(sport, {}))
    if weather in {"hot", "unsafe"} or kind == "recovery" or pending:
        reference, provenance = "", {}
    if weather not in {"hot", "unsafe"}:
        row["distance_m"] = _distance(
            basis, sport, minutes, calibrations[sport] if provenance else {}
        )
    intervals = {}
    if kind == "quality":
        intervals = _intervals(
            minutes, quality_cap, index, sport, weather == "cold", row["distance_m"]
        )
        if not intervals:
            kind = "aerobic"
            reference, provenance = "", {}
            row["reason"] = "时长不足以兼顾热身、主段和恢复，改为轻松有氧。"
    if provenance:
        row["calibration"] = provenance
    label = {"long": "长距离", "recovery": "恢复", "aerobic": "轻松有氧", "quality": "稳态"}
    cues = {
        "running": "平路轻松跑，脚步放松，疲劳时改走。",
        "cycling": "轻档匀速踩踏，肩颈放松。",
        "swimming": "在有救生保障的泳池轻松游，每趟到边检查呼吸和划水，动作散就休息。",
    }
    warm = min(10 if weather == "cold" else 5, minutes // 3)
    row.update(
        {
            "kind": kind,
            "title": SPORTS[sport] + label[kind],
            "effort": (
                "RPE 1–2/10，结束时更轻松。"
                if kind == "recovery"
                else "RPE 2–3/10，呼吸从容，停下就能说完整句子。"
            ),
            "detail": f"渐进热身 {warm} 分钟。{cues[sport]}最后 {warm} 分钟放松。",
            **intervals,
        }
    )
    row["detail"] += reference or "以体感为准，偏累就缩短。"
    if row["distance_m"]:
        row["detail"] += "总距离为估计，到时即可结束。"
    if kind == "long" or minutes >= 60:
        row["detail"] += "保持后程稳定，沿用已演练的饮水和补给。"
    if pending:
        row["pending_kind"] = pending
        row["title"] += " · 待复核" + ("质量课窗口" if pending == "quality" else "长课窗口")
    row["detail"] += {
        "hot": "高温已收量，选凉爽时段，仍闷热就休息。",
        "cold": "寒冷时延长渐进热身，路面结冰或水温不适就取消。",
        "unsafe": "只在确认安全的室内骑行台进行，否则休息。",
        "normal": "",
    }[weather]
    return row
