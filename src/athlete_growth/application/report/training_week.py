"""Bounded, read-only bridge from session evidence to weekly and plan review."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from athlete_growth.application.activity_links import resolve_activity_ids
from athlete_growth.application.performance.activity_evidence import ActivityEvidence
from athlete_growth.application.performance.session_analysis import evaluate_execution
from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.ports.activity_context import ActivityContextReader
from athlete_growth.ports.repositories import CanonicalRecordRepository

_MAX_WORKOUTS = 50
_DECLINING = {"lower_late", "late_output_lower"}


def summarize_training_week(
    athlete_id: str,
    records: CanonicalRecordRepository,
    *,
    end_date: date,
    timezone_name: str,
    plan: CanonicalRecord | None = None,
    context_reader: ActivityContextReader | None = None,
    now: datetime | None = None,
) -> dict[str, object]:
    """Describe observed execution; only confirmed plan links support adherence."""
    timezone = ZoneInfo(timezone_name)
    today = (now or datetime.now(UTC)).astimezone(timezone).date()
    start_date = end_date - timedelta(days=6)
    history = records.list_current(athlete_id, kind="activity")
    activities = sorted(
        (
            item for item in history
            if start_date <= item.occurred_at.astimezone(timezone).date() <= end_date
        ),
        key=lambda item: (item.occurred_at, item.record_id),
    )
    workouts: list[dict[str, object]] = []
    for activity in activities[:_MAX_WORKOUTS]:
        context = context_reader.read(activity) if context_reader else {}
        evidence = ActivityEvidence.prepare(activity, context)
        result = evaluate_execution(evidence, history)
        card = result.card
        workouts.append({
            "activity_id": activity.record_id,
            "date": activity.occurred_at.astimezone(timezone).date().isoformat(),
            "sport": evidence.sport,
            "summary": result.summary,
            "identified_type": card["type"],
            "type_source": card["source"],
            "execution_judgement": card["judgement"],
            "evidence_level": card["evidence_level"],
            "limitations": card["limitations"],
            "work_bout_count": card.get("work_bout_count"),
            "first_last_work_output_change_percent": card.get(
                "first_last_work_output_change_percent"
            ),
            "early_late_output_change_percent": card.get(
                "early_late_output_change_percent"
            ),
        })
    plan_execution: dict[str, object] | None = None
    if plan is not None:
        plan_id = str(plan.data.get("plan_id"))
        raw_sessions = plan.data.get("sessions")
        due = [
            item for item in raw_sessions if isinstance(item, dict)
            and isinstance(item.get("session_date"), str)
            and start_date.isoformat() <= str(item["session_date"])
            <= min(end_date, today).isoformat()
        ] if isinstance(raw_sessions, list) else []
        confirmations = {
            str(item.data.get("session_id")): item
            for item in records.list_current(athlete_id)
            if item.kind.startswith(f"plan-execution:{plan_id}:")
        }
        status_counts = {
            status: sum(
                confirmations[str(session.get("session_id"))].data.get("status") == status
                for session in due
                if str(session.get("session_id")) in confirmations
            )
            for status in ("completed", "partial", "skipped", "substituted")
        }
        confirmed_count = sum(
            str(session.get("session_id")) in confirmations for session in due
        )
        linked_ids = set(resolve_activity_ids(
            records, athlete_id,
            (str(entry.data["activity_id"]) for entry in confirmations.values()
             if entry.data.get("activity_id")),
            history,
        ).values())
        for workout in workouts:
            workout["plan_link_status"] = (
                "athlete_confirmed" if workout["activity_id"] in linked_ids
                else "unconfirmed"
            )
        complete_coverage = bool(due) and confirmed_count == len(due)
        plan_execution = {
            "plan_id": plan_id,
            "due_session_count": len(due),
            "confirmed_session_count": confirmed_count,
            "unreviewed_session_count": len(due) - confirmed_count,
            "status_counts": status_counts,
            "as_planned_completion_rate": (
                round(status_counts["completed"] / len(due), 3)
                if complete_coverage else None
            ),
            "completion_rate_basis": (
                "confirmed completed sessions / due sessions; "
                "partial and substituted shown separately"
                if complete_coverage
                else "unavailable until all due sessions are athlete-confirmed"
            ),
            "linked_activity_count": len(linked_ids),
            "activity_match_rule": "athlete-confirmed links only",
        }
    highlights = [
        {
            "activity_id": item["activity_id"],
            "date": item["date"],
            "sport": item["sport"],
            "identified_type": item["identified_type"],
            "execution_judgement": item["execution_judgement"],
            "evidence_level": item["evidence_level"],
        }
        for item in workouts if item["execution_judgement"] in _DECLINING
    ]
    return {
        "period": f"{start_date.isoformat()}/{end_date.isoformat()}",
        "activity_count": len(activities),
        "analyzed_activity_count": len(workouts),
        "activities_truncated": len(activities) > _MAX_WORKOUTS,
        "workouts": workouts,
        "execution_highlights": highlights[:10],
        "highlights_truncated": len(highlights) > 10,
        "plan_execution": plan_execution,
        "interpretation": (
            "Execution trends are descriptive. They do not prove fatigue or training effect; "
            "unconfirmed activity matches do not count toward plan completion."
        ),
    }
