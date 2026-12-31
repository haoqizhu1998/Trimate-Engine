"""Read-only season evidence. Durations are exposure, never a shared device score."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

from athlete_growth.application.analyze.load import recorded_rpe
from athlete_growth.application.performance.metrics import metric_value
from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.domain.safety import RiskLevel, SafetyAssessment
from athlete_growth.domain.sports import normalize_sport
from athlete_growth.domain.training import TrainingConstraints

from .service import TrainingPlanner

type Row = dict[str, Any]

SPORTS = {"running": "跑步", "cycling": "骑行", "swimming": "游泳", "triathlon": "铁三"}
_VENUES = {
    "lap_swimming": "泳池",
    "open_water_swimming": "公开水域",
    "treadmill_running": "跑步机",
    "trail_running": "越野",
    "road_running": "公路",
    "indoor_cycling": "室内骑行",
    "virtual_ride": "室内骑行",
    "road_cycling": "公路",
    "road_biking": "公路",
    "mountain_biking": "山地",
}


@dataclass(frozen=True)
class Observation:
    day: date
    sport: str
    minutes: int
    meters: float
    effort: str
    venue: str


@dataclass(frozen=True)
class Baseline:
    recent: list[Observation]
    habits: Row
    recorded_today: bool
    volume: int
    sport_budgets: dict[str, int]
    frequency: int
    experienced: list[str]
    quality_limit: int
    quality_minutes: int
    ease: bool
    blocked: bool
    can_progress: bool
    warnings: list[str]

    def cap(self, sport: str, *, long: bool = False) -> int:
        previous = [a.minutes for a in self.recent if a.sport == sport]
        if not previous:
            return 15
        if sport not in self.experienced:
            return min(25, max(previous))
        return max(previous) if long else min(max(previous), round(median(previous) * 1.2))

    def pace(self, sport: str) -> float | None:
        """Conservative distance estimate in metres/minute. Never infer a threshold."""
        speeds = [
            a.meters / a.minutes
            for a in self.recent
            if a.sport == sport and a.meters and a.effort != "quality"
        ]
        return median(speeds) if len(speeds) >= 2 else None


def _observation(
    record: CanonicalRecord, day: date, ratings: dict[str, float | None]
) -> Observation | None:
    data = record.data
    duration = metric_value(data, "duration_min")
    if not duration or not 1 <= duration <= 1440 or record.quality_flags:
        return None
    raw = str(data.get("sport")).strip().lower().replace(" ", "_")
    sport = normalize_sport(raw)
    rpe = ratings.get(record.record_id, recorded_rpe(record))
    kind = str(data.get("session_type", ""))
    hard_minutes = metric_value(data, "high_intensity_min") or 0
    if (
        (rpe is not None and 5 <= rpe <= 10)
        or 0 < hard_minutes <= duration
        or kind in {"quality", "interval", "intervals", "threshold", "tempo", "race"}
    ):
        effort = "quality"
    elif (rpe is not None and 0 < rpe <= 3) or kind in {"aerobic", "recovery", "easy"}:
        effort = "aerobic"
    else:
        effort = "unknown"
    venue = _VENUES.get(raw, "")
    if sport == "swimming" and metric_value(data, "pool_length_m"):
        venue = "泳池"
    return Observation(
        day, sport, int(duration), metric_value(data, "distance_m") or 0, effort, venue
    )


def _habits(history: list[Observation], today: date) -> Row:
    """Use local weekdays, including empty weeks. Do not classify missing effort as easy."""
    days: Counter[int] = Counter(d.weekday() for d in sorted({a.day for a in history}))
    counts = Counter((today - a.day).days // 7 for a in history)
    venues = Counter(a.venue for a in history if a.venue)
    efforts = Counter(a.effort for a in history)
    frequency = round(median(counts[w] for w in range(4)))
    return {
        "sessions_90d": len(history),
        "weekly_sessions_28d": frequency,
        "weekdays": [day for day, _ in days.most_common()],
        "weekday_sessions": sum(a.day.weekday() < 5 for a in history),
        "sport_counts": dict(Counter(a.sport for a in history)),
        "venues": dict(venues),
        "efforts": dict(efforts),
    }


def _contexts(load: Row, progress: Row, sports: list[str], notes: list[str]) -> bool:
    """Return a review flag, never a stand-alone reason to prescribe or diagnose."""
    rpe = load.get("independent_load") or {}
    check = False
    if rpe.get("total_7d") is not None and rpe.get("previous_3_week_mean") is not None:
        acute, typical = rpe["total_7d"], rpe["previous_3_week_mean"]
        notes.append(f"跨项目近7天时长×体感 {acute}，前三周周均 {typical}，不与设备分数相加。")
        check = acute > typical * 1.25
    for row in load.get("sports", []):
        name = SPORTS.get(row.get("sport"), "其他项目")
        rpe = row.get("independent_load") or {}
        if rpe.get("total_7d") is not None and rpe.get("previous_3_week_mean") is not None:
            notes.append(
                f"{name}近7天时长×体感 {rpe['total_7d']}，"
                f"前三周周均 {rpe['previous_3_week_mean']}。"
            )
        ratio = row.get("load_ratio")
        if ratio is not None and ratio > 1.25:
            notes.append(f"{name}同口径负荷高于前三周周均，结合时长与体感复核。")
            check = True
    for row in progress.get("sports", []):
        matched = row.get("matched_performance") or {}
        change = matched.get("median_change_percent")
        if (
            row.get("sport") not in sports
            or matched.get("confidence") != "moderate"
            or change is None
        ):
            continue
        notes.append(
            f"{SPORTS[row['sport']]}近六周同条件输出变化中位数 {change}%，需与完成感受一起看。"
        )
        check |= matched.get("direction") == "lower_output"
    return check


def _tolerated(item: Row) -> bool:
    planned = item.get("planned")
    completed = item.get("completed")
    return (
        item["effort"] in {"easy", "controlled"}
        and not item.get("reason")
        and (planned is None or (completed is not None and completed >= planned))
    )


def _strained(item: Row) -> bool:
    if item.get("reason") in {"time", "choice"} and item["effort"] == "stopped":
        return False
    return item["effort"] in {"hard", "max", "stopped"} or item.get("reason") in {
        "pain",
        "intensity",
        "fatigue",
    }


def assess(
    settings: Row,
    activities: list[CanonicalRecord],
    *,
    today: date,
    zone: ZoneInfo,
    safety: str,
    load: Row,
    progress: Row,
    feedback: list[Row],
) -> Baseline:
    notes: list[str] = []
    sports = settings["sports"]
    history: list[Observation] = []
    skipped = 0
    recorded_today = False
    # Reuse confirmed ratings for the load window. Explicit gaps override imported values.
    ratings = {
        row["record_id"]: row["rpe"]
        for sport in load.get("sports", [])
        for row in sport.get("load_evidence", [])
    }
    for item in activities:
        day = item.occurred_at.astimezone(zone).date()
        if item.kind != "activity" or not 0 <= (today - day).days < 90:
            continue
        recorded_today |= day == today
        sample = _observation(item, day, ratings)
        if sample:
            history.append(sample)
        else:
            skipped += 1
    history.sort(key=lambda a: (a.day, a.sport, a.minutes, a.effort, a.venue))
    # Do not drop the oldest completed weekday for an empty, still-open local day.
    as_of = today if history and history[-1].day == today else today - timedelta(days=1)
    recent = [a for a in history if (as_of - a.day).days < 28]
    chosen = [a for a in recent if a.sport in sports]
    habits = _habits([a for a in history if a.sport in sports], as_of)
    if skipped:
        notes.append(f"已排除 {skipped} 条时长无效或质量存疑的活动。")
    if habits["sessions_90d"]:
        weekdays = "、".join("周" + "一二三四五六日"[d] for d in habits["weekdays"][:3])
        places = "、".join(list(habits["venues"])[:3]) or "场地未知"
        effort = Counter(habits["efforts"])
        notes.append(
            f"过去90天所选项目常练于{weekdays}，{places}。"
            f"有氧 {effort['aerobic']} 次、较费力 {effort['quality']} 次、"
            f"强度未知 {effort['unknown']} 次。习惯只用于可练日内排序。"
        )
    decision = TrainingPlanner.volume_decision(
        start_date=as_of + timedelta(days=1),
        recent_sessions=tuple((a.sport, a.minutes, a.day) for a in chosen),
        constraints=TrainingConstraints(
            {d: 1440 for d in settings["days"]}, frozenset(), 7 * 1440, tuple(sports)
        ),
        safety=SafetyAssessment(RiskLevel(safety), (), (), (), ()),
    )
    weekly = decision.observed_week_minutes
    typical = decision.typical_prior_minutes
    frequency = habits["weekly_sessions_28d"]
    experienced = [
        s
        for s in sports
        if len({(as_of - a.day).days // 7 for a in chosen if a.sport == s}) >= 3
        and any(a.sport == s and (as_of - a.day).days < 7 for a in chosen)
    ]
    stable = bool(
        experienced
        and typical
        and frequency >= 2
        and all(weekly[:3])
        and 0.8 * typical <= weekly[0] <= 1.25 * typical
    )
    all_weeks = [sum(a.minutes for a in recent if (as_of - a.day).days // 7 == i) for i in range(4)]
    spike = bool(
        (typical and weekly[0] > 1.25 * typical)
        or (median(all_weeks[1:]) and all_weeks[0] > 1.25 * median(all_weeks[1:]))
    )
    if spike:
        notes.append("近期训练时长突增，已合并考虑其他项目的恢复成本，先收量。")
    review = _contexts(load, progress, sports, notes)
    responses = [f for f in feedback if 0 <= (today - date.fromisoformat(f["date"])).days < 28]
    latest = [f for f in responses if (today - date.fromisoformat(f["date"])).days < 7]
    pain = any(f.get("reason") == "pain" for f in latest)
    blocked = safety == "high" or pain
    strained = any(map(_strained, latest))
    ease = safety == "moderate" or strained or spike
    if blocked:
        notes.append("近期有疼痛反馈或高风险信号，暂停排课并寻求适当专业评估。")
    elif safety == "unknown":
        notes.append("缺少近期恢复信息，只排轻松备选。关键课窗口需另行复核。")
    elif safety == "moderate" or strained:
        notes.append("恢复信号偏高或关键课吃力，提前安排恢复周。")
    if not stable:
        experienced = []
        notes.append("近期记录不足或训练不连续，先恢复规律，暂不安排强度与长课。")
    # An isolated effort cannot create a full week's baseline. Reserve room for rest.
    slots = min(6, decision.session_limit, max(1, frequency))
    volume = min(weekly[0], typical or weekly[0], decision.target_minutes)
    if not typical or not weekly[0]:
        slots = min(decision.session_limit, 3 if len(sports) == 3 else 2)
        volume = min(weekly[0] or 20 * slots, 20 * slots)
    elif not stable:
        volume = min(volume, 30 * slots)
    if safety != "low":
        volume = min(volume, slots * 25)
    if blocked:
        volume = 0
    positives = {
        f["date"]
        for f in responses
        if f["sport"] == settings["focus"]
        and f["kind"] in {"quality", "long", "brick"}
        and _tolerated(f)
    }
    growth = bool(
        stable
        and not (ease or review or blocked or skipped)
        and safety == "low"
        and settings["mode"] != "maintain"
        and settings["focus"] in experienced
        and len(positives) >= 2
        and not any(map(_strained, responses))
    )
    # Protect each discipline from a surplus of available minutes in the other sports.
    sport_budgets: dict[str, int] = {}
    for sport in sports:
        weeks = [
            sum(a.minutes for a in chosen if a.sport == sport and (as_of - a.day).days // 7 == w)
            for w in range(4)
        ]
        if sport in experienced:
            sport_budgets[sport] = min(weeks[0], round(median(weeks)))
        elif weeks[0]:
            sport_budgets[sport] = min(weeks[0], 2 * 25 if len(sports) == 1 else 25)
        else:
            sport_budgets[sport] = 40 if len(sports) == 1 else 15
    # One long session also consumes one of the two cross-discipline key slots.
    limit = settings.get("quality_limit")
    quality = int(stable and volume >= 60 and limit != 0 and settings["mode"] != "maintain")
    quality_days = Counter(
        (as_of - d).days // 7 for d in {a.day for a in chosen if a.effort == "quality"}
    )
    if (
        quality
        and (limit is None or limit >= 2)
        and slots >= 5
        and volume >= 180
        and sum(count >= 2 for count in quality_days.values()) >= 3
    ):
        quality = 2
    hard_minutes = min(20, volume // 10)
    if not any(a.effort == "quality" for a in chosen):
        hard_minutes = min(6, hard_minutes)
    return Baseline(
        recent,
        habits,
        recorded_today,
        volume,
        sport_budgets,
        slots,
        experienced,
        quality,
        hard_minutes,
        ease,
        blocked,
        growth,
        notes,
    )
