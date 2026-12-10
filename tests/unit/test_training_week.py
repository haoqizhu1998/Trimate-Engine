from __future__ import annotations

import unittest
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from athlete_growth.adapters.storage import SQLitePlanningDraftRepository, SQLiteRecordStore
from athlete_growth.application.plan.workflow import PlanningWorkflow
from athlete_growth.application.report import ReportService
from athlete_growth.application.report.training_week import summarize_training_week
from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.domain.training import TrainingConstraints


class TrainingWeekTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = SQLiteRecordStore(Path(temporary.name) / "athlete.sqlite3")
        self.athlete_id = "athlete-a"
        self.plan = CanonicalRecord.create(
            athlete_id=self.athlete_id,
            kind="training-plan",
            occurred_at=datetime(2026, 10, 20, tzinfo=UTC),
            data={
                "plan_id": "plan-one", "start_date": "2026-10-20",
                "sessions": [
                    {"session_id": "session-1", "session_date": "2026-10-21",
                     "sport": "running", "duration_min": 21},
                    {"session_id": "session-2", "session_date": "2026-10-23",
                     "sport": "running", "duration_min": 40},
                ],
            },
        )
        self.store.save(self.plan)
        speeds = [4.0, 2.0, 3.9, 2.0, 3.5, 2.0, 3.4]
        laps = [{"duration_min": 3, "distance_m": speed * 180}
                for speed in speeds]
        self.activity = CanonicalRecord.create(
            athlete_id=self.athlete_id, kind="activity",
            occurred_at=datetime(2026, 10, 21, 8, tzinfo=UTC),
            data={"sport": "running", "duration_min": 21,
                  "distance_m": sum(row["distance_m"] for row in laps),
                  "laps": laps},
        )
        self.store.save(self.activity)

    def _summary(self) -> dict[str, object]:
        return summarize_training_week(
            self.athlete_id, self.store, end_date=date(2026, 10, 26),
            timezone_name="UTC", plan=self.plan,
            now=datetime(2026, 10, 27, tzinfo=UTC),
        )

    def test_workout_evidence_does_not_complete_unconfirmed_plan(self) -> None:
        summary = self._summary()
        self.assertEqual(summary["activity_count"], 1)
        workout = summary["workouts"][0]
        self.assertEqual(workout["identified_type"], "interval")
        self.assertEqual(workout["execution_judgement"], "lower_late")
        self.assertEqual(workout["plan_link_status"], "unconfirmed")
        plan = summary["plan_execution"]
        self.assertEqual(plan["due_session_count"], 2)
        self.assertEqual(plan["unreviewed_session_count"], 2)
        self.assertIsNone(plan["as_planned_completion_rate"])

    def test_rate_only_after_all_due_sessions_are_confirmed(self) -> None:
        for session_id, status, activity_id in (
            ("session-1", "completed", self.activity.record_id),
            ("session-2", "substituted", None),
        ):
            self.store.save(CanonicalRecord.create(
                athlete_id=self.athlete_id,
                kind=f"plan-execution:plan-one:{session_id}",
                occurred_at=datetime(2026, 10, 26, tzinfo=UTC),
                data={"session_id": session_id, "activity_id": activity_id,
                      "status": status},
            ))
        summary = self._summary()
        plan = summary["plan_execution"]
        self.assertEqual(plan["as_planned_completion_rate"], 0.5)
        self.assertEqual(plan["status_counts"]["substituted"], 1)
        self.assertEqual(summary["workouts"][0]["plan_link_status"], "athlete_confirmed")

    def test_weekly_report_exposes_same_execution_summary(self) -> None:
        report = ReportService(
            self.athlete_id, self.store, timezone_name="UTC"
        ).weekly(date(2026, 10, 26))
        self.assertIsNotNone(report.training_execution)
        self.assertEqual(report.training_execution["workouts"][0]["identified_type"],
                         "interval")
        self.assertIsNone(
            report.training_execution["plan_execution"]["as_planned_completion_rate"]
        )
        overlapping = ReportService(
            self.athlete_id, self.store, timezone_name="UTC"
        ).weekly(date(2026, 10, 27))
        self.assertEqual(
            overlapping.training_execution["plan_execution"]["plan_id"], "plan-one"
        )

    def test_multiple_overlapping_plans_do_not_create_one_week_completion_rate(self) -> None:
        self.store.save(CanonicalRecord.create(
            athlete_id=self.athlete_id, kind="training-plan",
            occurred_at=datetime(2026, 10, 22, tzinfo=UTC),
            data={"plan_id": "plan-two", "start_date": "2026-10-22",
                  "sessions": [{"session_id": "other", "session_date": "2026-10-23"}]},
        ))
        execution = ReportService(
            self.athlete_id, self.store, timezone_name="UTC"
        ).weekly(date(2026, 10, 26)).training_execution
        self.assertEqual(
            execution["plan_selection"], "multiple_overlapping_plans_review_separately"
        )
        self.assertIsNone(execution["plan_execution"])

    def test_plan_review_passes_session_evidence_into_update_preview(self) -> None:
        drafts = SQLitePlanningDraftRepository(self.store.database_file, self.store)
        workflow = PlanningWorkflow(
            self.athlete_id, self.store, drafts,
            clock=datetime(2026, 10, 27, 9, tzinfo=UTC),
        )
        proposed = workflow.propose_goal(
            idea="Run a 10K", goal_type="race", deadline=date(2027, 1, 1)
        )
        saved_goal = workflow.confirm_goal(
            str(proposed["proposal_id"]), int(proposed["revision"])
        )["goal"]
        preview = workflow.preview_plan(
            goal_id=str(saved_goal["goal_id"]), start_date=date(2026, 10, 27),
            constraints=TrainingConstraints(
                {1: 40, 3: 40}, frozenset(), 80, ("running",)
            ),
        )
        plan = workflow.confirm_plan(str(preview["preview_id"]), 1)["plan"]
        laps = self.activity.data["laps"]
        self.store.save(CanonicalRecord.create(
            athlete_id=self.athlete_id, kind="activity",
            occurred_at=datetime(2026, 10, 27, 8, tzinfo=UTC),
            data={"sport": "running", "duration_min": 21,
                  "distance_m": self.activity.data["distance_m"], "laps": laps},
        ))
        review = workflow.review_plan(str(plan["plan_id"]))
        self.assertEqual(
            review["training_execution"]["workouts"][0]["identified_type"], "interval"
        )
        update = workflow.preview_plan_update(plan_id=str(plan["plan_id"]))
        self.assertEqual(
            update["replanning_context"]["training_execution"]["workouts"][0]
            ["identified_type"], "interval"
        )


if __name__ == "__main__":
    unittest.main()
