"""Season coach acceptance examples. All dates, records and check-ins are synthetic."""

from __future__ import annotations

import copy
import json
import unittest
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from athlete_growth.application.plan.season import build_season
from athlete_growth.domain.records import CanonicalRecord

TODAY = date(2026, 11, 2)  # Monday
ZONE = ZoneInfo("Asia/Shanghai")
TRI = ["running", "cycling", "swimming"]
KEYS = {"quality", "long", "brick", "race"}


def day(n: int) -> str:
    return (TODAY + timedelta(days=n)).isoformat()


def record(n: int, sport: str, minutes: int, **data: Any) -> CanonicalRecord:
    return CanonicalRecord.create(
        athlete_id="synthetic",
        kind="activity",
        occurred_at=datetime.combine(TODAY + timedelta(days=n), time(6), ZONE),
        data={"sport": sport, "duration_min": minutes, **data},
    )


def base(sport: str = "running") -> list[CanonicalRecord]:
    return [
        record(
            n - w * 7,
            sport,
            minutes,
            rpe=6 if n == 2 else 3,
            distance_m=minutes * (40 if sport == "swimming" else 150),
        )
        for w in range(8, 0, -1)
        for n, minutes in [(0, 40), (2, 45), (4, 35), (6, 70)]
    ]


def multi() -> list[CanonicalRecord]:
    return [
        record(n - 7 * w, sport, minutes, rpe=6 if n == 2 else 3)
        for w in range(8, 0, -1)
        for n, sport, minutes in [
            (0, "lap_swimming", 40),
            (1, "indoor_cycling", 60),
            (2, "running", 45),
            (4, "running", 35),
            (5, "lap_swimming", 35),
            (6, "cycling", 100),
        ]
    ]


def event(n: int, role: str = "primary", sport: str = "running") -> dict[str, Any]:
    return {
        "date": day(n),
        "name": f"{role} 赛事",
        "role": role,
        "sport": sport,
        "distance_km": 10 if sport == "running" else 113,
        "target_min": 48,
    }


def response(n: int, effort: str = "controlled", reason: str = "") -> dict[str, Any]:
    return {
        "date": day(n),
        "id": day(n),
        "kind": "quality",
        "sport": "running",
        "effort": effort,
        "reason": reason,
        "completed": 4,
        "planned": 4,
    }


def plan(
    activities: list[CanonicalRecord] | None = None,
    *,
    safety: str = "low",
    feedback: list[dict[str, Any]] | None = None,
    calibrations: dict[str, Any] | None = None,
    progress: dict[str, Any] | None = None,
    load: dict[str, Any] | None = None,
    **settings: Any,
) -> dict[str, Any]:
    return build_season(
        {
            "weeks": 8,
            "start": day(0),
            "mode": "build",
            "focus": "running",
            "sports": ["running"],
            "days": list(range(7)),
            "quality_day": 2,
            "long_day": 6,
            "events": [],
            "weather": "normal",
            "blocked_dates": [],
            "indoor_bike": False,
            **settings,
        },
        base() if activities is None else activities,
        today=TODAY,
        zone=ZONE,
        safety=safety,
        calibrations=calibrations or {},
        progress=progress or {},
        load=load or {},
        feedback=feedback or [],
    )


def rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    return [s for w in result["weeks"] for s in w["sessions"]]


def work(week: dict[str, Any]) -> int:
    return sum(s["duration_min"] or 0 for s in week["sessions"])


class SeasonTests(unittest.TestCase):
    def test_replay_date_ids_habits_and_protected_days(self) -> None:
        history = multi()
        original = copy.deepcopy(history)
        result = plan(history, weeks=52, sports=TRI, days=[0, 2, 5, 6], blocked_dates=[day(2)])
        self.assertEqual(
            result,
            plan(
                list(reversed(history)),
                weeks=52,
                sports=TRI,
                days=[0, 2, 5, 6],
                blocked_dates=[day(2)],
            ),
        )
        self.assertEqual(history, original)
        json.dumps(result, allow_nan=False)
        sessions = rows(result)
        self.assertEqual([s["date"] for s in sessions], [day(n) for n in range(364)])
        self.assertEqual(len({s["id"] for s in sessions}), 364)
        self.assertEqual(sessions[2]["kind"], "rest")
        self.assertIn("室内", str(result["habits"]))
        self.assertIn("泳池", str(result["habits"]))
        for i, session in enumerate(sessions):
            if i % 7 in {1, 3, 4}:
                self.assertEqual(session["kind"], "rest")
            self.assertFalse(session["locked"])
            for field in ("title", "reason", "detail", "effort", "id"):
                self.assertTrue(session[field])
        self.assertEqual(result["weeks"][1]["status"], "forecast_only")
        self.assertEqual([s["id"] for s in sessions[:7]], [s["id"] for s in rows(plan(weeks=1))])

    def test_total_and_key_budgets_precede_distribution(self) -> None:
        out = plan(multi(), sports=TRI, quality_limit=3)
        self.assertTrue(set(TRI) <= {s["sport"] for s in out["weeks"][0]["sessions"]})
        self.assertEqual(rows(out)[2]["kind"], "quality")
        self.assertEqual(rows(out)[6]["kind"], "long")
        self.assertLessEqual(rows(out)[5]["duration_min"] or 0, 20)
        for week in out["weeks"]:
            sessions = week["sessions"]
            self.assertLessEqual(work(week), week["weekly_ceiling_min"])
            self.assertLessEqual(week["weekly_ceiling_min"], 315)
            self.assertLessEqual(sum(s["kind"] in KEYS for s in sessions), 2)
            self.assertLessEqual(
                sum(s["kind"] == "quality" for s in sessions), week["quality_limit"]
            )
            self.assertLessEqual(
                sum(s.get("quality_min", 0) for s in sessions), week["quality_ceiling_min"]
            )
        seq = rows(out)
        self.assertFalse(
            any(a["kind"] in KEYS and b["kind"] in KEYS for a, b in zip(seq, seq[1:], strict=False))
        )
        self.assertNotIn("quality", {s["kind"] for s in rows(plan(quality_limit=0))})
        self.assertTrue(
            {s["sport"] for s in rows(plan(multi(), sports=TRI, days=[2, 6]))} >= set(TRI)
        )

    def test_cold_start_inactivity_and_unknown_recovery(self) -> None:
        for records in ([], base()[:-4], [record(-1, "running", 180)]):
            out = plan(records)
            self.assertFalse(any(s["kind"] in KEYS for s in rows(out)))
            self.assertLessEqual(work(out["weeks"][0]), 60)
            self.assertLessEqual(max(s["duration_min"] or 0 for s in rows(out)), 30)
        for safety in ("moderate", "unknown"):
            result = plan(safety=safety)
            self.assertFalse(any(s["kind"] in KEYS for s in rows(result)))
            self.assertLessEqual(work(result["weeks"][0]), 190)
        self.assertTrue(
            any(s.get("pending_kind") == "quality" for s in rows(plan(safety="unknown"))[7:])
        )
        self.assertTrue(all(s["kind"] == "rest" for s in rows(plan(days=[]))))

    def test_no_training_for_pain_or_high_risk_even_on_race_day(self) -> None:
        cases: list[dict[str, Any]] = [
            {"safety": "high"},
            {"feedback": [response(-1, "stopped", "pain")]},
        ]
        for kwargs in cases:
            result = plan(mode="race", events=[event(6)], **kwargs)
            self.assertTrue(result["blocked"])
            self.assertTrue(all(s["kind"] == "rest" for s in rows(result)))

    def test_easier_week_is_elastic_and_time_shortage_is_not_fatigue(self) -> None:
        standard = plan()
        self.assertIn("恢复", standard["weeks"][3]["phase"])
        self.assertLess(work(standard["weeks"][3]), work(standard["weeks"][2]))
        hard = plan(feedback=[response(-1, "hard", "fatigue")])
        self.assertIn("恢复", hard["weeks"][0]["phase"])
        self.assertLess(work(hard["weeks"][0]), work(standard["weeks"][0]))
        self.assertNotIn("quality", {s["kind"] for s in rows(hard)[:7]})
        time_limited = plan(feedback=[response(-1, "stopped", "time")])
        self.assertNotIn("恢复", time_limited["weeks"][0]["phase"])

    def test_only_repeat_confirmed_tolerance_permits_one_conditional_step(self) -> None:
        positive = [response(-5), response(-12)]
        for feedback in (
            [],
            positive[:1],
            [response(-5), response(-5)],
            [response(-5), {**response(-12), "completed": 2}],
        ):
            self.assertLessEqual(
                max(w["weekly_ceiling_min"] for w in plan(feedback=feedback)["weeks"]), 190
            )
        up = plan(feedback=positive, weeks=16)
        self.assertEqual(up["weeks"][0]["weekly_ceiling_min"], 190)
        self.assertGreater(up["weeks"][4]["weekly_ceiling_min"], 190)
        self.assertLessEqual(max(w["weekly_ceiling_min"] for w in up["weeks"]), 206)
        self.assertLessEqual(
            max(w["weekly_ceiling_min"] for w in plan(mode="maintain", feedback=positive)["weeks"]),
            190,
        )

    def test_previous_week_across_sports_and_actuals_on_refresh(self) -> None:
        normal = plan()
        overload = plan([*base(), record(-1, "cycling", 180, rpe=8)])
        self.assertLess(work(overload["weeks"][0]), work(normal["weeks"][0]))
        self.assertNotIn("quality", {s["kind"] for s in rows(overload)[:7]})
        refreshed = plan([*base(), record(0, "running", 80)], start=day(-2))
        self.assertTrue(all(s["kind"] == "rest" for s in rows(refreshed)[:3]))
        self.assertLessEqual(work(refreshed["weeks"][0]), 190 - 80 - 70)
        self.assertLessEqual(work(plan(base() + [record(-3, "running", 280)])["weeks"][0]), 190)

    def test_taper_event_substitution_and_review(self) -> None:
        events = [event(13, "check"), event(27, "experience"), event(48)]
        season = plan(events=events, mode="race")
        for index in (1, 3, 6):
            w = season["weeks"][index]
            self.assertEqual([s["kind"] for s in w["sessions"] if s["kind"] in KEYS], ["race"])
            self.assertIn("复核", rows(season)[7 * (index + 1)]["reason"])
        self.assertIn("减量", season["weeks"][5]["phase"])
        self.assertLess(work(season["weeks"][5]), work(season["weeks"][4]))
        self.assertIn("赛后", season["weeks"][7]["phase"])
        faster = plan(events=[{**e, "target_min": 25} for e in events], mode="race")
        self.assertEqual([work(w) for w in season["weeks"]], [work(w) for w in faster["weeks"]])
        clash = plan(events=[event(41, "experience"), event(48)], mode="race")
        self.assertEqual(rows(clash)[41]["kind"], "rest")
        cases: list[dict[str, Any]] = [
            {"blocked_dates": [day(6)]},
            {"days": [0, 1]},
            {"safety": "unknown"},
        ]
        for extra in cases:
            self.assertEqual(rows(plan(events=[event(6)], mode="race", **extra))[6]["kind"], "rest")

    def test_brick_replaces_long_with_one_shared_duration(self) -> None:
        tri = plan(multi(), mode="race", sports=TRI, events=[event(48, "primary", "triathlon")])
        bricks = [s for s in rows(tri) if s["kind"] == "brick"]
        self.assertTrue(bricks)
        for brick in bricks:
            self.assertIn("骑", brick["detail"])
            self.assertIn("跑", brick["detail"])
            self.assertLessEqual(brick["duration_min"], 100)
        self.assertFalse(any(s["kind"] == "brick" for s in rows(plan(base(), sports=TRI))))

    def test_sport_bands_expire_and_work_is_bounded(self) -> None:
        for sport, value, unit in (
            ("running", 5, "/公里"),
            ("swimming", 2, "/100米"),
            ("cycling", 200, "W"),
        ):
            bands = {
                "easy": {"min": value, "max": value * 1.2},
                "steady": {"min": value, "max": value * 1.1},
            }
            reference = {
                sport: {
                    "sport": sport,
                    "status": "current",
                    "tested_on": day(-110),
                    "record_id": "synthetic",
                    "reference_bands": bands,
                }
            }
            sessions = rows(plan(base(sport), sports=[sport], focus=sport, calibrations=reference))
            self.assertIn(unit, sessions[2]["detail"])
            self.assertTrue(all(unit not in s["detail"] for s in sessions[11:]))
            self.assertEqual(sessions[2]["distance_m"] is None, sport == "cycling")
            quality = [s for s in sessions if s["kind"] == "quality"]
            self.assertGreater(len({s["reps"] for s in quality}), 1)
            for q in quality:
                self.assertIn("组间", q["detail"])
                self.assertIn("RPE", q["effort"])
                self.assertLess(q["quality_min"], q["duration_min"])

    def test_unsafe_hot_and_cold_conditions(self) -> None:
        self.assertFalse(any(s["duration_min"] for s in rows(plan(weather="unsafe"))))
        indoor = rows(plan(multi(), sports=TRI, weather="unsafe", indoor_bike=True))
        self.assertEqual({s["sport"] for s in indoor}, {"rest", "cycling"})
        self.assertFalse(any(s["kind"] in KEYS for s in indoor))
        hot = plan(weather="hot")
        self.assertLess(work(hot["weeks"][0]), work(plan()["weeks"][0]))
        self.assertTrue(all("高温" in s["detail"] for s in rows(hot) if s["kind"] != "rest"))
        self.assertIn("热身", rows(plan(weather="cold"))[2]["detail"])

    def test_tightly_spaced_secondary_cannot_reserve_primary_day_for_recovery(self) -> None:
        season = plan(events=[event(5, "experience"), event(6)], mode="race")
        self.assertEqual(rows(season)[5]["kind"], "rest")
        self.assertEqual(rows(season)[6]["kind"], "race")
        check_next_week = plan(events=[event(7, "check")], mode="race")
        self.assertEqual(rows(check_next_week)[6]["kind"], "rest")
        self.assertEqual(rows(check_next_week)[7]["kind"], "race")
        overlap = plan(events=[event(2, "experience"), event(6, "check")])
        self.assertEqual(rows(overlap)[2]["kind"], "rest")
        self.assertEqual(rows(overlap)[6]["kind"], "race")

    def test_rotate_three_disciplines_when_windows_are_scarce(self) -> None:
        for days in [[2, 4, 6], [2, 6], [2]]:
            result = plan(multi(), sports=TRI, days=days)
            self.assertTrue(set(TRI) <= {s["sport"] for s in rows(result)[:21]})
            if len(days) == 3:
                self.assertTrue(set(TRI) <= {s["sport"] for s in rows(result)[:7]})

    def test_distance_variants_do_not_imply_thresholds(self) -> None:
        for sport in ("running", "swimming"):
            seq = rows(plan(base(sport), sports=[sport], focus=sport))
            quality = [s for s in seq if s["kind"] == "quality"]
            self.assertGreaterEqual(len({s["repeat_m"] for s in quality}), 2)
            for item in quality:
                self.assertIn("米", item["detail"])
                self.assertNotIn("配速参考", item["detail"])
                self.assertLess(item["repeat_m"] * item["reps"], item["distance_m"])

    def test_objective_context_conflicts_with_good_feedback(self) -> None:
        feedback = [response(-5), response(-12)]
        load = {"independent_load": {"total_7d": 900, "previous_3_week_mean": 400}}
        slow = {
            "sports": [
                {
                    "sport": "running",
                    "matched_performance": {
                        "direction": "lower_output",
                        "median_change_percent": -4,
                        "confidence": "moderate",
                    },
                }
            ]
        }
        for result in (plan(feedback=feedback, load=load), plan(feedback=feedback, progress=slow)):
            self.assertLessEqual(max(w["weekly_ceiling_min"] for w in result["weeks"]), 190)

    def test_partial_week_flags_future_and_local_date_are_not_completed_proof(self) -> None:
        from dataclasses import replace

        skipped = replace(record(0, "running", 900), quality_flags=("bad",))
        result = plan([*base(), skipped, record(1, "running", 900)])
        self.assertEqual(rows(result)[0]["kind"], "rest")
        self.assertLessEqual(result["weeks"][0]["weekly_ceiling_min"], 190)
        self.assertIn("已排除 1", str(result["warnings"]))

    def test_no_quality_for_three_isolated_days_or_one_sport_in_others_baseline(self) -> None:
        light = [record(-1 - w * 7, "running", 65) for w in range(4)]
        self.assertFalse(any(s["kind"] in KEYS for s in rows(plan(light))))
        mixed = plan(
            [*base("cycling"), record(-2, "running", 10)],
            sports=["running", "cycling"],
            focus="running",
        )
        for row in rows(mixed):
            if row["sport"] == "running":
                self.assertNotIn(row["kind"], KEYS)
                self.assertLessEqual(row["duration_min"], 10)

    def test_other_effort_scale_must_not_unlock_two_hard_sessions(self) -> None:
        history = [
            record(n - 7 * w, "running", 50, rpe=7, rpe_scale="6-20")
            for w in range(1, 7)
            for n in range(6)
        ]
        result = plan(history, days=list(range(6)), quality_day=1, long_day=6, quality_limit=3)
        self.assertLessEqual(sum(s["kind"] == "quality" for s in rows(result)[:7]), 1)

    def test_two_quality_windows_share_budget_only_after_repeated_exposure(self) -> None:
        history = [
            record(n - 7 * w, "running", 50, rpe=6 if n in {1, 4} else 3)
            for w in range(1, 7)
            for n in range(6)
        ]
        settings = {"days": list(range(6)), "quality_day": 1, "long_day": 6}
        result = plan(history, quality_limit=3, **settings)
        first = result["weeks"][0]
        quality = [s for s in first["sessions"] if s["kind"] == "quality"]
        self.assertEqual(len(quality), 2)
        self.assertLessEqual(sum(s["quality_min"] for s in quality), first["quality_ceiling_min"])
        one = plan(history, quality_limit=1, **settings)
        self.assertEqual(sum(s["kind"] == "quality" for s in rows(one)[:7]), 1)
        with_long = plan(history, quality_limit=3)
        self.assertEqual(sum(s["kind"] == "quality" for s in rows(with_long)[:7]), 1)
        novice = plan([*base(), record(-1, "running", 5, rpe=8)], quality_limit=3, **settings)
        self.assertLessEqual(sum(s["kind"] == "quality" for s in rows(novice)[:7]), 1)

    def test_before_sunday_long_even_when_week_starts_sunday(self) -> None:
        result = plan(multi(), sports=TRI, start=day(6))
        for session in rows(result):
            if date.fromisoformat(session["date"]).weekday() == 5:
                self.assertLessEqual(session["duration_min"] or 0, 20)
                self.assertNotIn(session["kind"], KEYS)

    def test_no_transfer_of_bike_minutes_to_running(self) -> None:
        records = [
            record(n - 7 * w, sport, length)
            for w in range(1, 6)
            for n, sport, length in (
                (0, "running", 40),
                (1, "cycling", 85),
                (2, "cycling", 80),
                (4, "cycling", 120),
                (6, "cycling", 90),
            )
        ]
        result = plan(records, sports=["running", "cycling"])
        for w in result["weeks"]:
            self.assertLessEqual(
                sum(s["duration_min"] or 0 for s in w["sessions"] if s["sport"] == "running"), 40
            )

    def test_brick_and_quality_consume_exact_two_sport_budgets(self) -> None:
        mixed = [
            record(n - 7 * w, sport, minutes)
            for w in range(1, 5)
            for n, sport, minutes in [(0, "cycling", 75), (2, "running", 50), (4, "swimming", 40)]
        ]
        result = plan(
            mixed,
            sports=TRI,
            focus="cycling",
            mode="race",
            days=[2, 4, 6],
            events=[event(48, "primary", "triathlon")],
        )
        week = result["weeks"][0]
        self.assertTrue(any(s["kind"] == "brick" for s in week["sessions"]))
        totals = {sport: 0 for sport in TRI}
        for s in week["sessions"]:
            if s["kind"] == "brick":
                totals["running"] += s["run_min"]
                totals["cycling"] += s["duration_min"] - s["run_min"]
            elif s["sport"] in TRI:
                totals[s["sport"]] += s["duration_min"]
        self.assertLessEqual(totals["cycling"], 75)
        self.assertLessEqual(totals["running"], 50)
        self.assertLessEqual(totals["swimming"], 40)
