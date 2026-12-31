"""Sport-aware descriptive analysis; never infer unobserved thresholds or race results."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from statistics import median
from typing import cast
from zoneinfo import ZoneInfo

from athlete_growth.application.activity_links import current_activities, efforts
from athlete_growth.application.analyze.load import comparable_load_window
from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.domain.sports import SPORTS as SPORTS
from athlete_growth.domain.sports import normalize_sport as normalize_sport
from athlete_growth.ports.activity_context import ActivityContextReader
from athlete_growth.ports.repositories import CanonicalRecordRepository, CurrentRecordLookup

from .activity_evidence import ActivityEvidence
from .endurance import external_volume, independent_load, load_evidence
from .matched import matched_performance
from .metrics import metric_value, performance_metrics
from .segments import segment_page
from .session_analysis import analyze_session


class EndurancePerformanceService:
    """Read only current, athlete-owned canonical records and report evidence gaps."""

    def __init__(
        self,
        athlete_id: str,
        records: CanonicalRecordRepository,
        *,
        timezone_name: str = "UTC",
        now: datetime | None = None,
        context_reader: ActivityContextReader | None = None,
    ) -> None:
        self.athlete_id = athlete_id
        self.records = records
        self.timezone = ZoneInfo(timezone_name)
        self.now = now or datetime.now(UTC)
        self.context_reader = context_reader

    def _context(self, record: CanonicalRecord) -> dict[str, object]:
        return self.context_reader.read(record) if self.context_reader else {}

    @staticmethod
    def _current(activities: list[CanonicalRecord], record_id: str) -> CanonicalRecord:
        selected = next((item for item in activities if item.record_id == record_id), None)
        if selected is None:
            raise ValueError("current activity record not found")
        return selected

    def _activity(self, record_id: str) -> CanonicalRecord:
        if isinstance(self.records, CurrentRecordLookup):
            record = self.records.get_current(self.athlete_id, record_id, kind="activity")
            if record is None:
                raise ValueError("current activity record not found")
            return record
        return self._current(self.records.list_current(self.athlete_id, kind="activity"), record_id)

    def get_activity_detail(self, record_id: str) -> dict[str, object]:
        record = self._activity(record_id)
        context = self._context(record)
        return ActivityEvidence.prepare(record, context).public_detail()

    def analyze_session(
        self,
        record_id: str,
        *,
        aerobic_context: object = None,
    ) -> dict[str, object]:
        activities = self.records.list_current(self.athlete_id, kind="activity")
        record = self._current(activities, record_id)
        return analyze_session(
            record, activities, self._context(record), aerobic_context=aerobic_context
        )

    def get_activity_segment_page(
        self, record_id: str, *, offset: int = 0, limit: int = 50
    ) -> dict[str, object]:
        """Review every recorded device lap through bounded, stable pages."""
        if offset < 0 or not 1 <= limit <= 100:
            raise ValueError("segment page offset or limit is invalid")
        record = self._activity(record_id)
        return segment_page(record, self._context(record), offset=offset, limit=limit)

    def get_sport_baseline(self, sport: str, *, days: int = 90) -> dict[str, object]:
        if sport not in SPORTS or not 7 <= days <= 365:
            raise ValueError("sport or baseline window is invalid")
        start = self.now - timedelta(days=days)
        activities = [
            record
            for record in current_activities(
                self.records, self.athlete_id, start=start, end=self.now,
            )
            if normalize_sport(record.data.get("sport")) == sport
        ]
        activities.sort(key=lambda item: item.occurred_at, reverse=True)
        valid = [
            record
            for record in activities
            if not record.quality_flags
            and (metric_value(record.data, "duration_min") or 0) > 0
            and (metric_value(record.data, "distance_m") or 0) > 0
        ]
        key = {
            "running": "pace_min_per_km",
            "cycling": "speed_km_per_hour",
            "swimming": "pace_min_per_100m",
        }.get(sport)
        values = [
            performance_metrics(
                sport,
                metric_value(record.data, "duration_min"),
                metric_value(record.data, "distance_m"),
            )
            for record in valid
        ]
        descriptive = (
            {
                "median_duration_min": round(
                    median(metric_value(item.data, "duration_min") or 0 for item in valid), 2
                ),
                "median_distance_m": round(
                    median(metric_value(item.data, "distance_m") or 0 for item in valid), 2
                ),
            }
            if valid
            else {}
        )
        if key and values:
            descriptive[key] = round(median(item[key] for item in values), 3)
        gaps = []
        if len(valid) < 3:
            gaps.append("fewer than three quality-checked sessions; baseline is insufficient")
        if len(valid) < len(activities):
            gaps.append("some sessions lacked distance/duration or had quality flags")
        if sport == "triathlon":
            gaps.append("triathlon legs are not combined into a single pace or speed baseline")
        return {
            "sport": sport,
            "window_days": days,
            "sample_count": len(valid),
            "total_sessions": len(activities),
            "status": "descriptive" if len(valid) >= 3 else "insufficient",
            "descriptive_metrics": descriptive,
            "evidence_ids": [item.record_id for item in valid[:50]],
            "latest_activity_at": activities[0].occurred_at.isoformat() if activities else None,
            "data_gaps": gaps,
            "interpretation": "observed history only; not a threshold or performance prediction",
        }

    def get_training_load_context(
        self, *, sport: str | None = None, end_date: date | None = None
    ) -> dict[str, object]:
        if sport is not None and sport not in SPORTS:
            raise ValueError("training load sport is invalid")
        today = self.now.astimezone(self.timezone).date()
        end_day = end_date or today
        if end_day > today:
            raise ValueError("training load end date is in the future")
        as_of = datetime.combine(end_day, time.max, tzinfo=self.timezone).astimezone(UTC)
        start_day = end_day - timedelta(days=27)
        acute_day = end_day - timedelta(days=6)
        start = datetime.combine(start_day, time.min, tzinfo=self.timezone).astimezone(UTC)
        acute_start = datetime.combine(acute_day, time.min, tzinfo=self.timezone).astimezone(UTC)
        cutoff = min(as_of, self.now.astimezone(UTC))
        activities = current_activities(self.records, self.athlete_id, start=start, end=cutoff)
        selected_sports = (sport,) if sport is not None else SPORTS
        activities = [
            row for row in activities if normalize_sport(row.data.get("sport")) in selected_sports
        ]
        ratings = efforts(self.records, self.athlete_id, activities, cutoff)
        rows = []
        for selected in selected_sports:
            history = [
                record
                for record in activities
                if normalize_sport(record.data.get("sport")) == selected
            ]
            if not history and sport is None:
                continue
            recent = [record for record in history if record.occurred_at >= acute_start]
            load = comparable_load_window(
                history, as_of=cutoff, acute_start=acute_start, zone=self.timezone, ratings=ratings,
            )
            gaps = list(load.gaps)
            volume = external_volume(history, end_day, self.timezone)
            duration = volume["duration_min"]
            distance = volume["distance_m"]
            if duration["covered_7d"] < len(recent) or distance["covered_7d"] < len(recent):
                gaps.append("some activities lack quality-checked duration or distance")
            sources = {ref.source for row in history for ref in row.evidence}
            if len(sources) > 1:
                gaps.append("multiple recording sources; check device changes and missing sync")
            if end_day == today:
                gaps.append("current day may be incomplete")
            rows.append(
                {
                    "sport": selected,
                    "sessions_7d": len(recent),
                    "minutes_7d": duration["known_7d"] or 0,
                    "distance_m_7d": distance["known_7d"] or 0,
                    "sessions_28d": len(history),
                    "load_method": load.method,
                    "load_7d": load.acute,
                    "load_7d_complete": bool(recent) and load.acute_count == len(recent),
                    "load_7d_sessions": load.acute_count,
                    "independent_load": independent_load(history, ratings, end_day, self.timezone),
                    "external_volume": volume,
                    "load_evidence": load_evidence(history, ratings, self.timezone),
                    "load_28d_weekly_average": load.chronic_weekly,
                    "load_ratio": load.ratio,
                    "comparable_load_sessions": load.comparable_count,
                    "data_gaps": gaps,
                }
            )
        return {
            "window": {"start": start_day.isoformat(), "end": end_day.isoformat()},
            "sports": rows,
            "independent_load": independent_load(activities, ratings, end_day, self.timezone),
            "interpretation": (
                "Separate sports and score methods; a load ratio is descriptive context "
                "only and never an injury prediction or clearance to add training."
            ),
        }

    def get_sport_progress_context(
        self, *, sport: str | None = None, end_date: date | None = None
    ) -> dict[str, object]:
        """Six local-time weeks of observed exposure, without inferring fitness or readiness."""
        if sport is not None and sport not in SPORTS:
            raise ValueError("progress sport is invalid")
        today = self.now.astimezone(self.timezone).date()
        end_day = end_date or today
        if end_day > today:
            raise ValueError("progress end date is in the future")
        start_day = end_day - timedelta(days=41)
        cutoff = min(self.now.astimezone(UTC),
                     datetime.combine(end_day, time.max, tzinfo=self.timezone).astimezone(UTC))
        start = datetime.combine(start_day, time.min, tzinfo=self.timezone)
        activities = current_activities(self.records, self.athlete_id, start=start, end=cutoff)
        selected_sports = (sport,) if sport is not None else SPORTS
        activities = [
            row for row in activities if normalize_sport(row.data.get("sport")) in selected_sports
        ]
        ratings = efforts(self.records, self.athlete_id, activities, cutoff)
        rows: list[dict[str, object]] = []
        for selected in selected_sports:
            history = [
                record
                for record in activities
                if normalize_sport(record.data.get("sport")) == selected
            ]
            if not history and sport is None:
                continue
            weeks: list[dict[str, object]] = []
            for index in range(6):
                week_start = start_day + timedelta(days=index * 7)
                week_end = week_start + timedelta(days=6)
                observed = [
                    record
                    for record in history
                    if week_start <= record.occurred_at.astimezone(self.timezone).date() <= week_end
                ]
                usable = [record for record in observed if not record.quality_flags]
                duration_values = [
                    value
                    for record in usable
                    if (value := metric_value(record.data, "duration_min"))
                ]
                distance_values = [
                    value
                    for record in usable
                    if (value := metric_value(record.data, "distance_m"))
                ]
                weeks.append(
                    {
                        "start": week_start.isoformat(),
                        "end": week_end.isoformat(),
                        "sessions": len(observed),
                        "quality_checked_sessions": len(usable),
                        "sources": sorted({ref.source for row in observed for ref in row.evidence}),
                        "duration_min": round(sum(duration_values), 2),
                        "duration_coverage": len(duration_values),
                        "distance_m": round(sum(distance_values), 2),
                        "distance_coverage": len(distance_values),
                        "evidence_ids": [record.record_id for record in observed[:20]],
                        "evidence_truncated": len(observed) > 20,
                    }
                )
            first = sum(cast(float, week["duration_min"]) for week in weeks[:3])
            last = sum(cast(float, week["duration_min"]) for week in weeks[3:])
            complete = all(week["duration_coverage"] == week["sessions"] for week in weeks)
            gaps = []
            if not complete:
                gaps.append("some sessions lack usable duration or have quality flags")
            if any(week["sessions"] == 0 for week in weeks):
                complete = False
                gaps.append("empty weeks may mean rest or incomplete sync; verify source coverage")
            if len({ref.source for row in history for ref in row.evidence}) > 1:
                gaps.append("multiple recording sources; verify any gaps during device switches")
            if end_day == today:
                gaps.append("current day may be incomplete")
            if selected == "triathlon":
                gaps.append("multisport distance is not comparable to single-sport distance")
            rows.append(
                {
                    "sport": selected,
                    "weeks": weeks,
                    "first_21d_duration_min": round(first, 2),
                    "last_21d_duration_min": round(last, 2),
                    "duration_change_percent": (
                        round((last - first) / first * 100, 1) if first > 0 and complete else None
                    ),
                    "matched_performance": matched_performance(
                        history, selected, ratings, end_day, self.timezone,
                    ),
                    "fitness_trend": "not_determined",
                    "data_gaps": gaps,
                }
            )
        return {
            "window": {"start": start_day.isoformat(), "end": end_day.isoformat()},
            "sports": rows,
            "interpretation": (
                "Six rolling seven-day exposure windows, not calendar weeks. "
                "Duration change is descriptive, not fitness progress, overload, "
                "injury risk, or permission to add training. Compare standardized "
                "performance and recovery separately before making a decision."
            ),
        }

    def compare_plan_actual(
        self, plan_id: str, session_id: str, activity_id: str
    ) -> dict[str, object]:
        plan = next(
            (
                item
                for item in self.records.list_current(self.athlete_id, kind="training-plan")
                if str(item.data.get("plan_id")) == plan_id
            ),
            None,
        )
        if plan is None:
            raise ValueError("current training-plan record not found")
        raw_sessions = plan.data.get("sessions")
        if not isinstance(raw_sessions, list):
            raise ValueError("plan sessions are unavailable")
        session = next(
            (
                item
                for item in raw_sessions
                if isinstance(item, dict) and str(item.get("session_id")) == session_id
            ),
            None,
        )
        if session is None:
            raise ValueError("planned session not found")
        activity = self._activity(activity_id)
        planned_sport = normalize_sport(session.get("sport"))
        actual_sport = normalize_sport(activity.data.get("sport"))
        planned_duration = session.get("duration_min")
        actual_duration = metric_value(activity.data, "duration_min")
        planned_distance = session.get("distance_m")
        actual_distance = metric_value(activity.data, "distance_m")
        planned_day = str(session.get("session_date"))
        actual_day = activity.occurred_at.astimezone(self.timezone).date().isoformat()
        delta = (
            round(actual_duration - float(planned_duration), 2)
            if isinstance(planned_duration, (int, float))
            and not isinstance(planned_duration, bool)
            and actual_duration is not None
            else None
        )
        distance_delta = (
            round(actual_distance - float(planned_distance), 2)
            if isinstance(planned_distance, (int, float))
            and not isinstance(planned_distance, bool)
            and actual_distance is not None
            else None
        )
        gaps = []
        if actual_duration is None:
            gaps.append("actual duration unavailable")
        if actual_distance is None:
            gaps.append("actual distance unavailable")
        if planned_sport == "other" or actual_sport == "other":
            gaps.append("sport identity is not normalized")
        return {
            "plan_id": plan_id,
            "session_id": session_id,
            "activity_id": activity_id,
            "planned": {
                "date": planned_day,
                "sport": planned_sport,
                "duration_min": planned_duration,
                "distance_m": planned_distance,
                "intensity": session.get("intensity"),
            },
            "actual": {
                "date": actual_day,
                "sport": actual_sport,
                "duration_min": actual_duration,
                "distance_m": actual_distance,
            },
            "same_day": planned_day == actual_day,
            "same_sport": planned_sport == actual_sport and planned_sport != "other",
            "duration_delta_min": delta,
            "distance_delta_m": distance_delta,
            "quality_flags": list(activity.quality_flags),
            "data_gaps": gaps,
            "interpretation": (
                "descriptive comparison only; completion, effort and reason require user feedback"
            ),
        }
