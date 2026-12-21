"""Private Web workbench confirmations against an isolated synthetic athlete."""

from __future__ import annotations

import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from datetime import UTC, datetime
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from athlete_growth.interfaces.cli import main as cli
from athlete_growth.interfaces.mcp import server
from athlete_growth.interfaces.web.workbench import Workbench, WorkbenchError


class WebWorkbenchTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / "profile"
        with redirect_stdout(StringIO()):
            self.assertEqual(cli.main([
                "init", "--name", "Synthetic", "--timezone", "UTC",
                "--data-home", str(self.home),
            ]), 0)
        self.work = Workbench(self.home)
        self.entry = {
            "occurred_at": datetime.now(UTC).isoformat(), "fatigue": 2, "soreness": 1,
            "pain": 0, "mood": 8, "motivation": 7, "illness": False,
        }

    def call(self, name, **kwargs):
        return self.work.run({"name": name, "arguments": kwargs})

    def accept(self, pending):
        self.assertIs(pending["pending"], True)
        return self.work.run({"token": pending["token"], "consent": True})

    def test_catalog_is_exact_and_unknown_or_extra_fields_are_rejected(self):
        self.assertEqual(self.work.catalog(), server.tool_catalog())
        self.assertEqual(len(self.work.catalog()), 71)
        for body in (
            {"name": "not-a-tool"}, {"name": "get_sync_status", "arguments": {"home": "x"}},
            {"name": "propose_goal", "arguments": {}, "consent": True},
            {"name": "run_sync_now", "token": "invalid", "consent": True},
            {"name": "confirm_check_in", "arguments": {}},
        ):
            with self.assertRaises(WorkbenchError):
                self.work.run(body)
        self.assertEqual(self.call("list_open_planning_drafts")["result"]["drafts"], [])

    def test_check_in_requires_exact_preview_and_only_uses_server_side_copy_once(self):
        preview = self.call("preview_check_in", **self.entry)
        step = preview["next"]
        self.assertEqual(step["name"], "confirm_check_in")
        self.assertNotIn("pending", preview)
        for replacement in ({"mood": 9}, {"pain": False}, {"preview_hash": "x"}):
            with self.assertRaises(WorkbenchError):
                self.call(step["name"], **{**step["arguments"], **replacement})
        with self.assertRaises(WorkbenchError):
            Workbench(self.home).run(step)
        pending = self.work.run(step)
        self.assertEqual(pending["preview"], preview["result"])
        with self.assertRaises(WorkbenchError):
            self.work.run(step)
        self.assertEqual(self.call("get_recent_check_ins")["result"]["check_ins"], [])
        pending["arguments"]["mood"] = 3
        with self.assertRaises(WorkbenchError):
            self.work.run({"token": pending["token"], "consent": True, "arguments": {}})
        self.accept(pending)
        with self.assertRaises(WorkbenchError):
            self.accept(pending)
        entries = self.call("get_recent_check_ins")["result"]["check_ins"]
        self.assertEqual(entries[0]["responses"]["mood"], 8)

    def test_writing_a_draft_and_confirming_a_goal_or_plan_are_independent(self):
        stage = self.call("propose_goal", idea="10K", goal_type="race")
        self.assertFalse(self.call("list_open_planning_drafts")["result"]["drafts"])
        proposal = self.accept(stage)
        self.assertEqual(proposal["next"]["name"], "confirm_goal")
        self.assertFalse(self.call("list_goals")["result"]["goals"])
        goal = self.accept(self.work.run(proposal["next"]))["result"]["goal"]
        day = datetime.now(UTC).date()
        draft = self.accept(self.call(
            "preview_plan", goal_id=goal["goal_id"], start_date=day.isoformat(),
            available_minutes_by_weekday={str(day.weekday()): 45},
            max_weekly_minutes=45, sport="running",
        ))
        self.assertEqual(draft["next"]["name"], "confirm_plan")
        pending = self.work.run(draft["next"])
        self.assertEqual(pending["preview"]["plan"], draft["result"]["plan"])
        self.assertTrue(self.accept(pending)["result"]["confirmed"])
        choices = self.work.run({"choices": "training-plans"})["plans"]
        self.assertEqual(len(choices), 1)
        self.assertEqual(choices[0]["plan_id"], draft["result"]["plan"]["plan_id"])
        self.assertEqual(choices[0]["sessions"][0]["session_id"],
                         draft["result"]["plan"]["sessions"][0]["session_id"])
        self.assertNotIn("athlete_id", choices[0])
        self.assertNotIn("planning_context", choices[0])
        incomplete = self.accept(self.call("propose_goal", idea="Test"))
        self.assertNotIn("next", incomplete)
        change = self.accept(self.call(
            "preview_goal_change", action="delete", goal_id=goal["goal_id"], reason="test",
        ))
        self.assertEqual(change["next"]["name"], "confirm_goal_change")
        self.assertEqual(len(self.call("list_goals")["result"]["goals"]), 1)
        self.accept(self.work.run(change["next"]))
        self.assertFalse(self.call("list_goals")["result"]["goals"])

    def test_resume_only_reloads_open_drafts_and_still_requires_confirmation(self):
        draft = self.accept(self.call("propose_goal", idea="10K"))["result"]
        self.work = Workbench(self.home)
        key = draft["proposal_id"]
        selector = {"resume": {"draft_id": key, "revision": 1}}
        incomplete = self.work.run(selector)
        self.assertNotIn("next", incomplete)
        self.assertEqual(incomplete["result"]["missing_fields"], ["goal_type"])
        for invalid in (
            {**selector, "consent": True},
            {"resume": {"draft_id": key, "revision": True}},
            {"resume": {"draft_id": key, "revision": 1, "goal_type": "race"}},
        ):
            with self.assertRaises(WorkbenchError):
                self.work.run(invalid)
        self.accept(self.call(
            "propose_goal", proposal_id=key, expected_revision=1, goal_type="race",
        ))
        self.work = Workbench(self.home)
        with self.assertRaises(WorkbenchError):
            self.work.run(selector)
        selector["resume"]["revision"] = 2
        reviewed = self.work.run(selector)
        pending = self.work.run(reviewed["next"])
        self.assertFalse(self.call("list_goals")["result"]["goals"])
        self.assertEqual(pending["preview"]["proposed_goal"]["title"], "10K")
        self.assertTrue(self.accept(pending)["result"]["confirmed"])
        with self.assertRaises(WorkbenchError):
            self.work.run(selector)

    def test_resume_plan_and_goal_change_after_server_restart(self):
        draft = self.accept(self.call("propose_goal", idea="10K", goal_type="race"))
        goal = self.accept(self.work.run(draft["next"]))["result"]["goal"]
        day = datetime.now(UTC).date()
        plan = self.accept(self.call(
            "preview_plan", goal_id=goal["goal_id"], start_date=day.isoformat(),
            available_minutes_by_weekday={str(day.weekday()): 45},
            max_weekly_minutes=45, sport="running",
        ))
        change = self.accept(self.call(
            "preview_goal_change", action="delete", goal_id=goal["goal_id"], reason="test",
        ))
        self.work = Workbench(self.home)
        for draft in (plan, change):
            response = self.work.run({"resume": {
                "draft_id": draft["result"]["preview_id"], "revision": 1,
            }})
            self.assertEqual(response["next"], draft["next"])
            pending = self.work.run(response["next"])
            self.assertEqual(pending["preview"], response["result"])
        self.assertEqual(len(self.call("list_goals")["result"]["goals"]), 1)
        self.assertFalse(self.call("list_training_plans")["result"]["plans"])

    def test_decision_choice_must_be_allowed_and_outcome_displays_current_record(self):
        decision = self.call("preview_training_decision")
        step = decision["next"]
        self.assertNotIn("selected_option", step["arguments"])
        with self.assertRaises(WorkbenchError):
            self.call(step["name"], **step["arguments"], selected_option="usual")
        selection = self.call(step["name"], **step["arguments"], selected_option="easy")
        saved = self.accept(selection)["result"]
        outcome = self.call(
            "record_decision_outcome", decision_id=saved["decision_id"], expected_revision=0,
            completed=True, effect="same", pain_after=0,
        )
        self.assertEqual(outcome["preview"]["decision"]["selected_option"], "easy")
        self.assertIsNone(self.call("list_training_decisions")["result"]["decisions"][0]["feedback"])
        self.assertTrue(self.accept(outcome)["result"]["feedback"]["completed"])
        with self.assertRaises(WorkbenchError):
            self.call("record_decision_outcome", **outcome["arguments"])

    def test_tokens_expire_require_true_and_are_cleared_after_profile_switch(self):
        step = self.call("preview_training_preferences", changes={"aerobic_mixing": True})["next"]
        pending = self.call("propose_goal", idea="Test")
        with patch("athlete_growth.interfaces.web.workbench.time.monotonic", return_value=1e15):
            with self.assertRaises(WorkbenchError):
                self.accept(pending)
            with self.assertRaises(WorkbenchError):
                self.work.run(step)
        pending = self.call("propose_goal", idea="Test")
        with self.assertRaises(WorkbenchError):
            self.work.run({"token": pending["token"], "consent": 1})
        with self.assertRaises(WorkbenchError):
            self.accept(pending)
        other = self.call("propose_goal", idea="Test")
        with (
            patch.object(self.work.registry, "default_profile_id", return_value="other"),
            self.assertRaises(WorkbenchError),
        ):
            self.accept(other)
        with self.assertRaises(WorkbenchError):
            self.accept(other)
        self.assertFalse(self.call("list_open_planning_drafts")["result"]["drafts"])

    def test_device_import_has_no_early_effect_and_failure_is_sanitized(self):
        marker = "/private/secret"
        with patch.object(server, "call_tool", side_effect=OSError(marker)) as tool:
            pending = self.call("query_device_source", source="zepp", start_date="2026-10-01",
                                end_date="2026-10-02")
            tool.assert_not_called()
            with self.assertRaises(WorkbenchError) as failed:
                self.accept(pending)
            self.assertNotIn(marker, str(failed.exception))
            with self.assertRaises(WorkbenchError):
                self.accept(pending)
            tool.assert_called_once()
        with patch.object(server, "call_tool", return_value={"_image_base64": "YWJj"}) as tool:
            result = self.call("get_running_form_contact_sheet", job_id="example")
            self.assertEqual(result["image"], "YWJj")
            self.assertEqual(result["result"], {})

    def test_adaptation_cannot_be_confirmed_without_profile_preview_or_changed_midway(self):
        candidate = {"adaptation_id": "candidate", "reason": "test"}
        with patch.object(server, "call_tool", return_value={"candidate_adaptation": candidate}):
            with self.assertRaises(WorkbenchError):
                self.call("confirm_growth_adaptation", adaptation_id="candidate")
            result = self.call("get_growth_profile")
            forged = deepcopy(result["next"])
            forged["arguments"]["adaptation_id"] = "changed"
            with self.assertRaises(WorkbenchError):
                self.work.run(forged)
            ticket = self.work.run(result["next"])
            self.assertEqual(ticket["preview"]["candidate_adaptation"], candidate)
        # A changed candidate is rejected by the real product on execution.
        with self.assertRaises(WorkbenchError):
            self.accept(ticket)
        with patch.object(server, "call_tool", return_value={"active_adaptation": candidate}):
            revoke = self.call("revoke_growth_adaptation")
        with self.assertRaises(WorkbenchError):
            self.accept(revoke)

    def test_manual_sync_rechecks_scope_and_prevents_concurrent_execution(self):
        policy = {"enabled": True, "source": "garmin-cn"}
        with patch.object(server, "call_tool", return_value={"policies": [policy]}) as tool:
            pending = self.call("run_sync_now")
            self.assertEqual(tool.call_args.args[0], "get_sync_status")
            policy["enabled"] = False
            with self.assertRaises(WorkbenchError):
                self.accept(pending)
            self.assertEqual([c.args[0] for c in tool.call_args_list], ["get_sync_status"] * 2)

        actions = []

        def simulated(name, args, home):
            actions.append(name)
            if name == "get_sync_status":
                return {"policies": [{"enabled": True, "source": "garmin-cn"}]}
            with self.assertRaisesRegex(WorkbenchError, "正在处理"):
                self.accept(ticket)
            return {"status": "success"}

        with patch.object(server, "call_tool", side_effect=simulated):
            ticket = self.call("run_sync_now")
            self.assertEqual(self.accept(ticket)["result"]["status"], "success")
            self.assertEqual(actions, ["get_sync_status", "get_sync_status", "run_sync_now"])
            with self.assertRaises(WorkbenchError):
                self.accept(ticket)
