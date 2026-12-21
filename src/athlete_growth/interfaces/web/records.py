"""Read-only Web projections. Each request sees one profile-local SQLite snapshot."""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from athlete_growth.adapters.storage import ProfileRegistry, SQLiteRecordStore, VaultLayout
from athlete_growth.adapters.stored_fit_context import StoredFitContextReader
from athlete_growth.application.performance.activity_evidence import ActivityEvidence
from athlete_growth.application.performance.metrics import performance_metrics, temperature
from athlete_growth.application.performance.segments import segment_page
from athlete_growth.application.performance.session_analysis import analyze_session
from athlete_growth.application.report import ReportService, WellnessReport
from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.domain.sports import normalize_sport

_ACTIONS = {
    "Complete a check-in before relying on readiness guidance.":
        "尚未填写今日体感，训练准备度未知。",
    "Do not perform intense training today.": "今天暂停高强度训练。",
    "Seek appropriate healthcare professional guidance if symptoms are concerning or persistent.":
        "如有明显不适或症状持续，请咨询专业医护人员。",
    "Reduce intensity and reassess during the session.": "降低强度，训练中再次评估感受。",
    "Prefer easy activity and monitor how you feel.": "优先选择轻松活动，留意身体感受。",
    "Proceed within the approved plan and normal constraints.": "遵守已批准的计划和日常限制。",
}
_TYPES = {
    "continuous": "持续训练", "continuous_or_variable": "连续或变速训练",
    "recovery": "恢复训练", "long": "长距离训练",
    "long_relative_to_history": "较平时更长的训练", "interval": "间歇训练",
    "quality_unspecified": "质量课", "brick": "转换训练", "race": "比赛", "test": "测试",
    "multisport_unspecified": "多项运动",
}
_PERFORMANCE = ("pace_min_per_km", "speed_km_per_hour", "pace_min_per_100m")
_LAP_FIELDS = (
    "distance_m", "duration_min", "avg_hr", "avg_power_w", "elevation_gain_m",
    "elevation_loss_m", "avg_cadence_rpm",
)
_SPORT_LABELS = {
    "running": "跑步", "run": "跑步", "trail_running": "越野跑",
    "treadmill_running": "跑步机", "road_running": "公路跑", "track_running": "田径场跑步",
    "indoor_running": "室内跑", "virtual_run": "虚拟跑", "ultra_run": "超长距离跑",
    "walking": "步行", "walk": "步行", "indoor_walking": "室内步行", "hiking": "徒步",
    "mountaineering": "登山", "floor_climbing": "爬楼", "climbing": "攀岩",
    "cycling": "骑行", "biking": "骑行", "bike": "骑行", "road_biking": "公路骑行",
    "virtual_ride": "虚拟骑行", "indoor_cycling": "室内骑行", "mountain_biking": "山地骑行",
    "gravel_cycling": "砾石骑行", "e_bike_fitness": "电助力骑行",
    "swimming": "游泳", "swim": "游泳", "lap_swimming": "泳池游泳",
    "open_water_swimming": "公开水域游泳", "triathlon": "铁三", "multisport": "多项运动",
    "brick": "骑跑转换", "brick_workout": "骑跑转换", "bike_run_brick": "骑跑转换",
    "strength_training": "力量训练", "strength": "力量训练",
    "fitness_equipment": "健身器械", "yoga": "瑜伽", "pilates": "普拉提",
    "elliptical": "椭圆机", "rowing": "赛艇", "indoor_rowing": "划船机",
    "cardio_training": "有氧训练", "hiit": "高强度间歇", "tennis": "网球",
    "badminton": "羽毛球", "basketball": "篮球", "soccer": "足球",
    "snowboarding": "单板滑雪", "resort_skiing": "高山滑雪", "other": "其他",
}
_SOURCE_LABELS = {
    "garmin-cn": "佳明中国区", "garmin-global": "佳明国际区", "coros": "高驰",
    "zepp": "华米 Zepp", "apple-health": "苹果健康", "huawei-health": "华为运动健康",
    "suunto": "松拓", "file": "文件导入", "manual": "手动记录",
}


class _Snapshot(SQLiteRecordStore):
    """Borrow the same read transaction without invoking migrations or changing file modes."""

    def __init__(self, layout: VaultLayout, db: sqlite3.Connection) -> None:
        self.db = db
        self.layout = layout
        self.owner = layout.athlete_id
        self.tables = {
            row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        row = db.execute(
            "SELECT timezone_name FROM athlete_profiles WHERE athlete_id=?", (self.owner,)
        ).fetchone()
        if row is None:
            raise RuntimeError("default profile record is missing")
        self.zone = ZoneInfo(row["timezone_name"])
        self.now = datetime.now(UTC)

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        yield self.db

    def list_current(
        self, athlete_id: str, *, kind: str | None = None, start: datetime | None = None,
        end: datetime | None = None, connection: sqlite3.Connection | None = None,
    ) -> list[CanonicalRecord]:
        if "canonical_records" not in self.tables:
            return []  # A newly initialized profile may have no record schema yet.
        return super().list_current(
            athlete_id, kind=kind, start=start, end=min(end, self.now) if end else self.now,
            connection=self.db,
        )

    def revision(self) -> str:
        """Detect a committed import, correction or local date change without reading fields."""
        # Opening the first preview may create the empty storage schema.
        # This must not look like a saved activity in the polling UI.
        mark: tuple = (0, None, None)
        if "canonical_records" in self.tables:
            mark = tuple(self.db.execute(
                "SELECT COUNT(*), MAX(rowid), SUM(rowid) FROM canonical_records "
                "WHERE athlete_id=? AND is_current=1", (self.owner,),
            ).fetchone())
        sync = self.sync()
        return f"{self.now.astimezone(self.zone).date()}/{mark}/{sync['status']}/{sync['at']}"

    def sync(self) -> dict[str, object]:
        # Include manually started runs even if no background subscription exists.
        row = None
        if "automation_sync_runs" in self.tables:
            row = self.db.execute(
                "SELECT source, status, COALESCE(completed_at, started_at) AS stamp "
                "FROM automation_sync_runs WHERE athlete_id=? "
                "ORDER BY started_at DESC, run_id DESC LIMIT 1", (self.owner,),
            ).fetchone()
        if row is None:
            return {"source": None, "status": "unknown", "at": None}
        return {
            "source": row["source"], "status": row["status"],
            "at": datetime.fromisoformat(row["stamp"]).astimezone(self.zone).isoformat(),
        }


@contextmanager
def _snapshot(home: Path) -> Iterator[_Snapshot]:
    home = home.expanduser().resolve()
    owner = ProfileRegistry(home / "config.toml").default_profile_id()
    if not owner:
        raise RuntimeError("data home is not initialized")
    layout = VaultLayout(home, owner)
    if not layout.database_file.is_file():
        raise RuntimeError("default profile database is missing")
    with closing(sqlite3.connect(layout.database_file.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        yield _Snapshot(layout, db)


def _number(value: object) -> float | int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if math.isfinite(value) and value >= 0 else None


def _display_sport(raw: object) -> tuple[str, str]:
    """Group device variants for Web totals without expanding planning or calibration evidence."""
    key = raw.strip().lower().replace(" ", "_")[:80] if isinstance(raw, str) else ""
    if key in {"track_running", "ultra_run", "indoor_running", "virtual_run"}:
        return "running", key
    return normalize_sport(raw), key


def _activity(
    record: CanonicalRecord, zone: ZoneInfo, *, named: bool = False,
) -> dict[str, object]:
    start = record.occurred_at.astimezone(zone)
    sport, key = _display_sport(record.data.get("sport"))
    fields = (
        *_LAP_FIELDS, "max_hr", "training_load", "calories", "steps", "high_intensity_min",
        "avg_speed_mps", "pool_length_m", "lap_count", "recorded_sample_count", "avg_cadence_spm",
        "rpe", "max_power_w", "max_speed_mps", "normalized_power_w",
    )
    metrics = {key: _number(record.data.get(key)) for key in fields}
    output = performance_metrics(sport, metrics["duration_min"], metrics["distance_m"])
    sources = sorted({item.source for item in record.evidence if item.source in _SOURCE_LABELS})
    if not sources and record.data.get("origin") == "manual":
        sources = ["manual"]
    title = record.data.get("name")
    status = record.data.get("detail_status")
    return {
        "id": record.record_id, "date": start.date().isoformat(), "time": start.strftime("%H:%M"),
        "sport": sport, **metrics, **{key: output.get(key) for key in _PERFORMANCE},
        "avg_temperature_c": temperature(record.data, "avg_temperature_c"),
        "sources": sources,
        "source_label": " · ".join(_SOURCE_LABELS[k] for k in sources) or "来源未标明",
        "sport_type": key or "unknown",
        "sport_label": _SPORT_LABELS.get(key, key.replace("_", " ") or "项目未标明"),
        "detail_status": status if status in ("partial", "complete") else "summary_only",
        **({"name": title.strip()[:200] if isinstance(title, str) else ""} if named else {}),
    }


def _today(report: WellnessReport) -> dict[str, object]:
    hrv, metrics = report.hrv_context or {}, report.analytics.metrics
    result: dict[str, object] = {
        **{k: _number(report.objective.get(k)) for k in ("sleep_hours", "resting_hr", "steps")},
        "check_in": report.subjective is not None,
        "risk": report.safety.level.value,
        "actions": [_ACTIONS.get(s, s) for s in report.safety.actions],
        "hrv_ms": hrv.get("latest_night_ms") if hrv.get("is_current_night") else None,
        "hrv_7d_ms": hrv.get("recent_7d_mean_ms"),
        "hrv_21d_ms": hrv.get("prior_21d_mean_ms"),
        "hrv_7d_nights": hrv.get("recent_7d_nights"),
        "hrv_21d_nights": hrv.get("prior_21d_nights"),
        "sleep_28d_hours": _number(metrics.get("sleep_hours_baseline_28d")),
        "resting_hr_28d": _number(metrics.get("resting_hr_baseline_28d")),
        "load_7d": _number(metrics.get("acute_load")),
        "load_prior_weekly": _number(metrics.get("chronic_weekly_load")),
        "load_ratio": _number(metrics.get("acute_chronic_ratio")),
    }
    gaps = [] if result["check_in"] else ["未填写今日体感"]
    for k, label in (("sleep_hours", "睡眠时长"), ("resting_hr", "静息心率"),
                     ("hrv_ms", "昨夜 HRV"), ("load_ratio", "可比负荷数据")):
        if result[k] is None:
            gaps.append(f"缺少{label}")
    result["gaps"] = gaps
    return result


def _plans(store: _Snapshot, day: str) -> list[dict[str, object]]:
    # Same approved-version selection as GrowthDecisionService. Avoid reading
    # unrelated wellness history to locate a handful of execution confirmations.
    latest: dict[str, CanonicalRecord] = {}
    for plan in store.list_current(store.owner, kind="training-plan"):
        if plan.data.get("status") != "approved":
            continue
        goal = str(plan.data.get("goal_id"))
        previous = latest.get(goal)
        if previous is None or (
            _number(plan.data.get("version")) or 0, plan.created_at
        ) > (_number(previous.data.get("version")) or 0, previous.created_at):
            latest[goal] = plan
    rows: list[dict[str, object]] = []
    for plan in latest.values():
        sessions = plan.data.get("sessions")
        if not isinstance(sessions, list):
            continue
        for s in sessions:
            if not isinstance(s, dict) or s.get("session_date") != day:
                continue
            kind = f"plan-execution:{plan.data.get('plan_id')}:{s.get('session_id')}"
            outcomes = store.list_current(store.owner, kind=kind)
            status = outcomes[-1].data.get("status") if outcomes else "approved"
            intensity, category = s.get("intensity"), s.get("session_type")
            rows.append({
                "sport": normalize_sport(s.get("sport")),
                "duration_min": _number(s.get("duration_min")),
                "distance_m": _number(s.get("distance_m")),
                "intensity": intensity if intensity in ("easy", "quality") else None,
                "session_type": category if category in (
                    "aerobic", "quality", "long", "recovery", "brick",
                ) else None,
                "session_order": _number(s.get("session_order")) or 1,
                "status": status if status in (
                    "approved", "completed", "partial", "skipped", "substituted",
                ) else None,
            })
    return sorted(rows, key=lambda row: _number(row["session_order"]) or 1)


def revision(home: Path) -> str:
    with _snapshot(home) as store:
        return store.revision()


def dashboard(home: Path, *, all_history: bool = False) -> dict[str, object]:
    """The dashboard defaults to a bounded, unnamed view for the optional model."""
    with _snapshot(home) as store:
        day = store.now.astimezone(store.zone).date()
        start = day - timedelta(days=364)
        records = store.list_current(
            store.owner, kind="activity",
            start=None if all_history else datetime.combine(start, time.min, store.zone).astimezone(
                UTC
            ),
        )
        if all_history and records:
            start = records[0].occurred_at.astimezone(store.zone).date()
        report = ReportService(store.owner, store, timezone_name=store.zone.key).daily(day)
        return {
            "date": day.isoformat(), "start_date": start.isoformat(), "timezone": store.zone.key,
            "revision": store.revision(), "sync": store.sync(), "today": _today(report),
            "plans": _plans(store, day.isoformat()),
            "activities": [_activity(r, store.zone, named=all_history) for r in reversed(records)],
        }


def _laps(
    record: CanonicalRecord, context: dict[str, object], sport: str,
) -> tuple[list[dict[str, object]], list[str]]:
    laps: list[dict[str, object]] = []
    raw = record.data.get("laps")
    gaps: list[str] = []
    offset = 0
    while True:
        page = segment_page(record, context, offset=offset, limit=100)
        rows = page["segments"]
        assert isinstance(rows, list)
        for row in rows:
            lap: dict[str, object] = {
                k: _number(row.get(k)) for k in ("index", *_LAP_FIELDS, *_PERFORMANCE)
            }
            if sport == "running" and lap["pace_min_per_km"] is None:
                lap.update(performance_metrics(
                    sport, _number(lap["duration_min"]), _number(lap["distance_m"]),
                ))
            lap["avg_temperature_c"] = temperature(row, "avg_temperature_c")
            lap["comparison"] = row["comparison_to_previous"]
            # Zepp stores these optional observations outside the shared lap projection.
            if isinstance(raw, list) and len(laps) < len(raw):
                source = raw[len(laps)]
                if isinstance(source, dict):
                    for field in ("avg_cadence_spm", "max_hr"):
                        if (v := _number(source.get(field))) is not None:
                            lap[field] = v
            if "aligned_environment" in row:
                lap["aligned_environment"] = row["aligned_environment"]
            laps.append(lap)
        following = page["next_offset"]
        if following is None:
            break
        if not isinstance(following, int) or following <= offset:
            raise RuntimeError("invalid segment page")
        offset = following
    reported = page["source_reported_lap_count"]
    if not laps:
        gaps.append("没有可用的设备分圈记录")
    if len(laps) != reported:
        gaps.append(f"设备报告 {reported} 圈，实际读取 {len(laps)} 圈")
    if any(row["distance_m"] is None or row["duration_min"] is None for row in laps):
        gaps.append("部分圈段缺少距离或时长")
    if len(laps) != page["total_segments"] or any(
        row["index"] != i for i, row in enumerate(laps, 1)
    ):
        raise RuntimeError("incomplete segment page")
    return laps, gaps


def _feedback(card: Mapping[str, object], aerobic: object) -> list[str]:
    if isinstance(aerobic, dict):
        axes = aerobic["core_dimensions"]
        stability = axes["process_stability"]
        late = axes["late_endurance_maintenance"]
        outcome = {
            "output_consistent": "速度较稳定", "variable_output": "速度有波动",
        }.get(stability["status"], "记录覆盖不足，无法判断")
        maintenance = {
            "context_confounded": "环境或地形有差异，无法直接比较",
            "observed_change_context_limited": "缺少足够的环境或地形信息",
            "output_maintained": "速度保持稳定",
            "output_maintained_with_higher_hr": "速度保持稳定，心率升高",
            "output_lower": "后半程速度下降",
            "output_higher": "后半程速度上升",
            "output_observed_internal_coverage_limited": "心率覆盖不足",
            "output_maintained_internal_response_unknown": "速度保持稳定，心率变化未知",
        }.get(late["status"], "可比数据不足")
        cv = _number(stability["evidence"].get("speed_cv_percent"))
        if cv is not None and stability["status"] != "insufficient":
            outcome += f"，速度变异系数为 {cv:.1f}%"
        change = late["evidence"].get("output_change_percent")
        if isinstance(change, (int, float)) and late["status"] != "insufficient":
            maintenance += f"，后半程相对前半程的速度变化为 {change:+.1f}%"
        return [
            "缺少明确的心率或配速目标，未评定强度控制。",
            f"全程{outcome}。",
            f"比较前后半程时，{maintenance}。",
        ]
    output = "功率" if card.get("output_metric") == "power_w" else "速度"
    feedback = []
    if card.get("work_bout_count"):
        feedback.append(f"识别出 {card['work_bout_count']} 个工作段，需结合实际训练意图核对。")
    for key, periods in (
        ("first_last_work_output_change_percent", "末个工作段相对首个工作段的平均"),
        ("early_late_output_change_percent", "最后三分之一相对最初三分之一的中位"),
    ):
        value = card.get(key)
        if isinstance(value, (int, float)) and math.isfinite(value):
            feedback.append(f"{periods}{output}变化 {value:+.2f}%。")
    if card.get("type") == "long_relative_to_history":
        feedback.append("本次时长达到以往同项目时长中位数的 1.5 倍或以上。")
    return feedback or ["本次尚无可靠的分段趋势结论。"]


def session(home: Path, record_id: str) -> dict[str, object]:
    """One current activity, its evidence-bounded interpretation and all recorded laps."""
    with _snapshot(home) as store:
        record = (
            store.get_current(store.owner, record_id, kind="activity")
            if "canonical_records" in store.tables else None
        )
        if record is None or record.occurred_at > store.now:
            raise ValueError("current activity record not found")
        # Share one verified, in-memory FIT decode between the product analysis,
        # lap paging and the chart. Only allowlisted minute summaries leave this layer.
        context = StoredFitContextReader(store.layout.raw).read(record)
        history = store.list_current(store.owner, kind="activity")
        analysis = analyze_session(record, history, context)
        windows = ActivityEvidence.prepare(record, context).windows
        sport, _ = _display_sport(record.data.get("sport"))
        for window in windows:
            # Use only windows in which the FIT adapter verified elapsed time and speed.
            speed = _number(window.get("speed_mps_from_elapsed"))
            if speed and speed > 0:
                window.update(performance_metrics(sport, 1.0, speed * 60))
        card = analysis["type_specific_execution"]
        assert isinstance(card, dict)
        laps, gaps = _laps(record, context, sport)
        if record.quality_flags:
            gaps.append("活动有数据质量提示，圈段比较受限")
        if record.data.get("detail_status") == "partial":
            gaps.append("设备详情未全部入库")
        feedback = _feedback(card, analysis.get("aerobic_run_analysis"))
        if gaps and "aerobic_run_analysis" not in analysis:
            feedback = ["现有记录不足以判断分段趋势。"]
        return {
            "activity": _activity(record, store.zone),
            "type": _TYPES.get(card["type"], "暂未识别"),
            "feedback": feedback, "gaps": gaps, "laps": laps, "laps_complete": not gaps,
            "windows": windows, "windows_truncated": context.get("windows_truncated") is True,
            "comparable": analysis["similar_sessions"],
            "halves": analysis["lap_pacing_pattern"],
            "aerobic": analysis.get("aerobic_run_analysis"),
            "paging": analysis["segment_paging"],
        }
