"""Profile-local season calendar. Preview is deterministic and never touches storage."""

from __future__ import annotations

import hashlib
import json
import secrets
from collections.abc import Callable
from copy import deepcopy
from datetime import UTC, date, datetime, time, timedelta
from typing import cast
from zoneinfo import ZoneInfo

from athlete_growth.application.activity_links import resolve_activity_ids
from athlete_growth.application.calibration import SportCalibrationService
from athlete_growth.application.performance import EndurancePerformanceService, current_activities
from athlete_growth.application.performance.metrics import metric_value
from athlete_growth.application.preferences import current_training_preferences
from athlete_growth.application.report import ReportService
from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.domain.sports import normalize_sport
from athlete_growth.ports.repositories import CanonicalRecordRepository

from .calendar_changes import decide, ease, feedback, find, manual, refresh, sessions
from .calendar_inputs import (
    LABEL,
    SPORTS,
    Data,
    SeasonError,
    defaults,
    event_analysis,
    validate_settings,
)
from .season import build_season

KIND = "season-plan"
FIELDS = {
    "generate": {"settings"},
    "replan": {"week"},
    "review": set(),
    "feedback": {"id", "effort", "reason", "completed", "activity_id"},
    "edit": {"id", "patch"},
    "add": {"patch"},
    "accept": {"id"},
    "undo": {"id"},
    "dismiss": {"id"},
}


class SeasonConflict(ValueError):
    """The presented draft no longer represents the current inputs."""


def digest(data: object) -> str:
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def _analysis(
    plan: Data,
    activities: list[CanonicalRecord],
    today: date,
    load: Data,
    progress: Data,
    actual: list[Data],
) -> Data:
    independent = load["independent_load"]
    count, covered = independent["sessions_7d"], independent["covered_7d"]
    value = independent["total_7d"]
    summary = [
        f"近 7 天记录 {count} 次，{covered} 次有时长和 0–10 分主观强度。"
        + (
            f"独立负荷 {value:g}（分钟 × 主观强度）。"
            if value is not None
            else "证据不全，暂不汇总独立负荷。"
        )
        + "各设备原始负荷分开保留。"
    ]
    for row in load["sports"]:
        sport = row["sport"]
        if sport not in SPORTS:
            continue
        key = "duration_min" if sport == "cycling" else "distance_m"
        item = row["external_volume"][key]
        if item["known_7d"] is not None:
            unit = "分钟" if sport == "cycling" else "米"
            summary.append(
                f"{LABEL[sport]}近 7 天已记录 {item['known_7d']:g} {unit}，"
                f"覆盖 {item['covered_7d']}/{item['sessions_7d']} 次。"
            )
    result = []
    for item in progress["sports"]:
        match = item["matched_performance"]
        if item["sport"] not in SPORTS:
            continue
        metric = "功率" if item["sport"] == "cycling" else "速度"
        delta = match["median_change_percent"]
        result.append(
            f"{LABEL[item['sport']]}近 21 天与之前 21 天有 {match['pair_count']} 对相近训练。"
            + (
                f"{metric}变化中位数 {delta:+g}%，可信度中等，仍需留意环境。"
                if delta is not None
                else "样本或条件不足，先观察日常同类课。"
            )
        )
    if plan["weeks"]:
        start = plan["settings"]["start"]
        end = min(
            str(today), str(date.fromisoformat(plan["weeks"][-1]["start"]) + timedelta(days=6))
        )
        if start <= end:

            def due(weeks: list[Data]) -> int:
                return sum(
                    start <= s["date"] <= end and s["kind"] != "rest" for s in sessions(weeks)
                )

            observed = [a for a in actual if start <= a["date"] <= end]
            links = {f.get("activity_id") for f in plan["feedback"]}
            associated = sum(a["id"] in links for a in observed)
            result.insert(
                0,
                f"{start} 至 {end}，初版 {due(plan['initial'])} 课，"
                f"当前 {due(plan['weeks'])} 课。"
                + (
                    f"实际记录 {len(observed)} 次，已关联 {associated} 次。"
                    if observed
                    else "暂无实际活动记录。"
                )
                + "未关联不推断漏练。",
            )
    return {
        "summary": summary,
        "progress": result,
        "events": [event_analysis(e, activities, today) for e in plan["settings"]["events"]],
    }


def plan_warnings(plan: Data, today: date) -> list[str]:
    notices: list[str] = []
    cfg = plan["settings"]
    if not plan["weeks"]:
        return notices
    last = date.fromisoformat(plan["weeks"][-1]["start"]) + timedelta(days=6)
    if any(e["date"] < cfg["start"] or e["date"] > str(last) for e in cfg["events"]):
        notices.append("有赛事在展示周期之外，完整备赛安排需调整起始日或周数。")
    previous_key = None
    for week in plan["weeks"]:
        rows = [s for s in week["sessions"] if s["kind"] != "rest" and s["date"] >= str(today)]
        if not rows:
            continue
        over = sum(s.get("duration_min") or 0 for s in rows) > week["weekly_ceiling_min"]
        quality = sum(s["kind"] == "quality" for s in rows) > week["quality_limit"]
        conflict = False
        for row in rows:
            d = date.fromisoformat(row["date"])
            if row["kind"] in ("quality", "brick", "race", "long"):
                if previous_key and (d - previous_key).days < 2:
                    conflict = True
                previous_key = d
            if row["locked"] and (
                d.weekday() not in cfg["days"]
                or str(d) in cfg["blocked_dates"]
                or cfg["weather"] == "unsafe"
                or (row["sport"] not in cfg["sports"] and row["sport"] != "triathlon")
            ):
                conflict = True
        if over or quality or conflict:
            notices.append(
                f"第 {week['index']} 周有总量、关键课间隔或可练条件冲突，"
                "请在执行前检查手动安排与锁定课。"
            )
    return notices


def _mutate(
    plan: Data,
    req: Data,
    today: date,
    actual: list[Data],
    safety: str,
    generate: Callable[[], Data],
) -> str:
    action = req["action"]
    if action not in FIELDS or set(req) - {"revision", "action"} - FIELDS[action]:
        raise SeasonError("未知操作或字段")
    if not plan["weeks"] and action != "generate":
        raise SeasonError("请先生成周期")
    day = str(today)
    if action == "feedback":
        message = feedback(plan, req, day, actual)
        if safety != "high":
            message += ease(plan, day, find(plan["feedback"], req["id"]))
        return message
    if action == "dismiss":
        plan["suggestions"].remove(find(plan["suggestions"], req["id"]))
        return "忽略这条建议，保留原课。"
    if safety == "high":
        raise SeasonError("当前有风险信号，暂停排课和调整，先核对身体状况。")
    if action in ("generate", "review", "replan"):
        reset = False
        if action == "generate":
            plan["settings"] = validate_settings(
                req["settings"], plan["settings"], today, existing=bool(plan["weeks"])
            )
            if plan["weeks"]:
                last_day = date.fromisoformat(plan["weeks"][-1]["start"]) + timedelta(days=6)
                reset = last_day < today and plan["settings"]["start"] >= day
                if reset:
                    plan.update(weeks=[], initial=[], changes=[], suggestions=[], feedback=[])
        output = generate()
        if output.get("blocked"):
            raise SeasonError("请先核对当前风险和排课限制。")
        refresh(
            plan,
            output,
            day,
            req["week"] if action == "replan" else None,
            recorded_today=any(a["date"] == day for a in actual),
        )
        if reset:
            return "旧周期已经结束，确认后封存旧版并开始新的周期。"
        return "已按训练记录与赛事顺序重算。保留历史和锁定课，未完成的训练不追补。"
    if action in ("edit", "add"):
        if safety != "low":
            patch = req["patch"]
            if (
                action == "add"
                or not isinstance(patch, dict)
                or set(patch) - {"skip", "locked", "title"}
            ):
                raise SeasonError("恢复待复核，可取消或锁定，暂不增加或改动训练。")
        return manual(plan, req, day)
    if safety != "low" and action == "undo":
        raise SeasonError("当前恢复信息不足或存在异常，暂不能撤销减量。")
    return decide(plan, req, day)


def season_request(
    owner: str,
    store: CanonicalRecordRepository,
    zone: ZoneInfo,
    request: Data | None,
    *,
    check_owner: Callable[[], bool],
    now: datetime | None = None,
) -> Data:
    now = now or datetime.now(UTC)
    today = now.astimezone(zone).date()
    projection = store.list_current_ids(owner)

    def revision(ids: tuple[str, ...]) -> str:
        return digest((owner, zone.key, str(today), ids))

    token = revision(projection)
    if request is not None and request.get("revision") != token:
        raise SeasonConflict("档案或训练数据已变化，请刷新后重新预览。")
    saved = store.list_current(owner, kind=KIND)
    if len(saved) > 1:
        raise SeasonConflict("请先核对周期版本。")
    previous = saved[0].record_id if saved else None
    plan: Data = (
        deepcopy(saved[0].data)
        if saved
        else {
            "version": 0,
            "initial": [],
            "weeks": [],
            "warnings": [],
            "feedback": [],
            "changes": [],
            "suggestions": [],
        }
    )
    begin = today - timedelta(days=89)
    since = min(
        begin, date.fromisoformat(plan["settings"]["start"]) - timedelta(days=1) if saved else begin
    )
    history = current_activities(
        store, owner, start=datetime.combine(since, time.min, tzinfo=zone), end=now
    )
    activities = [a for a in history if a.occurred_at.astimezone(zone).date() >= begin]
    actual = [
        {
            "id": a.record_id,
            "sport": normalize_sport(a.data.get("sport")),
            "date": str(a.occurred_at.astimezone(zone).date()),
            "duration_min": metric_value(a.data, "duration_min"),
            "distance_m": metric_value(a.data, "distance_m"),
        }
        for a in history
        if normalize_sport(a.data.get("sport")) in LABEL
    ]
    links = resolve_activity_ids(
        store, owner, (f["activity_id"] for f in plan["feedback"] if f.get("activity_id")), history
    )
    for f in plan["feedback"]:
        if rid := f.get("activity_id"):
            f["activity_id"] = links.get(rid)
    if not saved:
        prefs = cast(Data, current_training_preferences(store, owner)["preferences"])
        plan["settings"] = defaults(activities, today, zone, prefs)
    report = ReportService(owner, store, timezone_name=zone.key).daily(today)
    safety = report.safety.level.value
    subject = report.subjective or {}
    if safety == "low" and (
        subject.get("illness") is not False
        or any(type(subject.get(k)) not in (float, int) for k in ("pain", "soreness", "fatigue"))
    ):
        safety = "unknown"

    score = subject.get("pain")
    if safety != "high" and isinstance(score, (int, float)) and score > 0:
        safety = "moderate"

    def pain() -> bool:
        return any(
            f["reason"] == "pain" and 0 <= (today - date.fromisoformat(f["date"])).days < 7
            for f in plan["feedback"]
        )

    current_safety = safety
    if pain():
        safety = "high"
    perf = EndurancePerformanceService(owner, store, timezone_name=zone.key, now=now)
    load = perf.get_training_load_context()
    progress = perf.get_sport_progress_context()

    def generate() -> Data:
        service = SportCalibrationService(owner, store, today=today)
        return build_season(
            plan["settings"],
            activities,
            today=today,
            zone=zone,
            safety=safety,
            calibrations={s: service.get(s) for s in SPORTS},
            load=load,
            progress=progress,
            feedback=plan["feedback"],
        )

    result: Data = {}
    if request is not None:
        req = dict(request)
        confirm = req.pop("confirm_hash", None)
        plan["version"] += 1
        try:
            result["message"] = _mutate(plan, req, today, actual, safety, generate)
        except SeasonError:
            raise
        except (KeyError, TypeError, OverflowError, ValueError):
            raise SeasonError("请检查日期、项目和输入字段。") from None
        stamp = digest((req, plan))
        if "confirm_hash" in request:
            if (
                not isinstance(confirm, str)
                or not confirm.isascii()
                or not secrets.compare_digest(stamp, confirm)
                or not check_owner()
            ):
                raise SeasonConflict("确认内容已变化，请重新预览。")
            record = CanonicalRecord.create(
                athlete_id=owner, kind=KIND, occurred_at=now, data=plan, supersedes_id=previous
            )
            try:
                store.replace_singleton(
                    owner, KIND, previous, record, expected_projection=projection
                )
            except ValueError:
                raise SeasonConflict("记录已更新，请重新预览。") from None
            projection = tuple(sorted({record.record_id, *projection} - {previous}))
            token = revision(projection)
            result["message"] = "已保存。" + result["message"]
        else:
            result["preview_hash"] = stamp
    if not check_owner() or store.list_current_ids(owner) != projection:
        raise SeasonConflict("资料刚刚更新，请刷新查看当前版本。")
    blocked = current_safety == "high" or pain()
    result.update(plan)
    result["warnings"] = list(plan["warnings"])
    result["warnings"] += plan_warnings(plan, today)
    if blocked:
        result["warnings"].insert(
            0, "已暂停排课。先核对疼痛或异常信号，保存的安排不能作为训练许可。"
        )
    elif current_safety != "low":
        result["warnings"].insert(0, "今日恢复信息不全或有异常。只作保守安排，不据此增加强度。")
    result.update(
        today=str(today),
        revision=token,
        activities=actual,
        blocked=blocked,
        analysis=_analysis(plan, activities, today, load, progress, actual),
    )
    return result
