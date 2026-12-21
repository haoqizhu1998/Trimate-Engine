"""Synthetic evidence and stub model only. No personal data or network."""

import json
import unittest
from decimal import Decimal

from athlete_growth.interfaces.web import coach
from athlete_growth.ports.model_provider import ModelCapabilities, ModelRequest, ModelResponse


class StubProvider:
    def __init__(self, cost="0.002"):
        self.cost = Decimal(cost)
        self.calls = []

    def capabilities(self):
        return ModelCapabilities("fake", True, False, ("text",), 8192)

    def estimate_cost(self, request):
        return self.cost

    def generate(self, request: ModelRequest):
        self.calls.append(request)
        return ModelResponse(
            "fake", "stub", "ok", {}, request.evidence_ids + ("extra",), "", self.cost
        )

    def healthcheck(self):
        return True


class CoachTests(unittest.TestCase):
    def setUp(self):
        self.dashboard = {
            "date": "2025-03-03",
            "sync": {"status": "completed", "source": "private"},
            "today": {
                "risk": "unknown",
                "check_in": False,
                "sleep_hours": 6.25,
                "sleep_28d_hours": 7.75,
                "steps": 0,
                "hrv_ms": "private",
                "resting_hr": float("nan"),
                "actions": ["private"],
            },
            "activities": [
                {"date": "2025-03-03", "sport": "running", "distance_m": 5100},
                {"date": "2025-03-02", "sport": "running", "distance_m": 3600},
                {"date": "2025-02-25", "sport": "private", "duration_min": 10},
                {"date": "2025-02-24", "sport": "cycling", "duration_min": 12},
                {"date": "2025-03-04", "sport": "swimming", "duration_min": 20},
            ],
        }

    def test_local_day_and_seven_days_are_distinct_without_dates_or_user_fields(self):
        request = coach.build_request(self.dashboard, None, "  有哪些变化？ ")
        self.assertEqual(request.risk_level, "unknown")
        self.assertNotIn("private", repr(request))
        self.assertNotIn("2025", repr(request))
        body = json.loads(request.user)
        self.assertEqual(body["问题"], "有哪些变化？")
        self.assertEqual(
            body["身体指标"], {"当晚睡眠小时": 6.25, "近28天平均睡眠小时": 7.75, "步数": 0}
        )
        self.assertFalse(body["已签到"])
        self.assertEqual(body["今日活动"]["跑步"]["距离米"], 5100)
        week = body["近7天活动（含今日）"]
        self.assertEqual(set(week), {"跑步", "其他"})
        self.assertEqual(week["跑步"], {"次数": 2, "距离米": 8700})
        self.assertNotIn("距离米", week["其他"])

    def test_session_has_only_aggregate_numbers_and_no_daily_health_data(self):
        activity = {
            "sport": "swimming",
            "id": "private",
            "date": "2025-03-02",
            "time": "07:08",
            "distance_m": 800,
            "avg_hr": True,
            "max_hr": -1,
            "lat": 22.5467,
            "avg_power_w": float("inf"),
            "calories": "private",
            "route": "private",
        }
        detail = {
            "activity": activity,
            "type": "private",
            "feedback": ["private"],
            "laps_complete": True,
            "laps": [{"index": i, "avg_hr": 100 + i, "note": "private"} for i in range(200)],
        }
        request = coach.build_request(self.dashboard, detail, "")
        body = json.loads(request.user)
        self.assertNotIn("身体指标", body)
        self.assertEqual(body["本次活动"], {"项目": "游泳", "距离米": 800})
        self.assertEqual(body["按圈数分组的圈均值"]["前组"]["平均心率bpm"], 149.5)
        self.assertEqual(body["按圈数分组的圈均值"]["后组"]["平均心率bpm"], 249.5)
        for s in ("private", "2025", "07:08", "22.5467"):
            self.assertNotIn(s, repr(request))
        self.assertLess(len(request.user), 500)

    def test_too_few_laps_are_never_sent_as_individual_evidence(self):
        detail = {
            "activity": {"sport": "running", "distance_m": 1000},
            "laps_complete": True,
            "laps": [{"avg_hr": 123}, {"avg_hr": 156}],
        }
        self.assertNotIn("123", coach.build_request(self.dashboard, detail, "").user)

    def test_partial_or_unverified_laps_are_excluded_regardless_of_length(self):
        detail = {
            "activity": {"sport": "running", "distance_m": 1000},
            "laps": [{"avg_hr": 123}] * 10,
        }
        for record in (detail, dict(detail, laps_complete=False)):
            request = coach.build_request(self.dashboard, record, "")
            self.assertNotIn("123", request.user)
            self.assertEqual(request.evidence_ids, ("本次活动",))

    def test_no_metrics_cannot_become_evidence_from_counts_or_gaps(self):
        detail = {
            "activity": {"sport": "cycling"},
            "laps_complete": True,
            "laps": [{"avg_hr": 123}, {}, {"avg_hr": 156}, {}],
        }
        empty = coach.build_request(self.dashboard, detail, "")
        self.assertFalse(empty.evidence_ids)
        self.assertEqual(json.loads(empty.user), {"问题": ""})
        daily = coach.build_request({"today": {"hrv_7d_nights": 0}}, None, "")
        self.assertFalse(daily.evidence_ids)
        self.assertNotIn("最近同步成功", daily.user)

    def test_explicit_consent_exact_preview_and_minimal_in_memory_audit(self):
        request = coach.build_request(self.dashboard, None, "测试问题")
        provider = StubProvider()
        result = coach.generate(provider, request, consent=True)
        self.assertEqual(provider.calls, [request])
        self.assertEqual(result.evidence_ids, request.evidence_ids)
        self.assertEqual(coach._AUDIT[-1].provider, "fake")
        self.assertNotIn("测试问题", repr(coach._AUDIT[-1]))

    def test_no_call_without_consent_budget_evidence_or_with_high_risk(self):
        request = coach.build_request(self.dashboard, None, "")
        self.dashboard["today"]["risk"] = "high"
        high = coach.build_request(self.dashboard, None, "")
        empty = coach.build_request({"today": {"check_in": False}}, None, "测试")
        for item, cost, consent in (
            (request, "0", False),
            (request, "0.0101", True),
            (high, "0", True),
            (empty, "0", True),
        ):
            with self.subTest(cost=cost, risk=item.risk_level, consent=consent):
                provider = StubProvider(cost)
                result = coach.generate(provider, item, consent=consent)
                self.assertEqual(result.provider, "offline-rules")
                self.assertFalse(provider.calls)

    def test_question_length_is_bounded(self):
        with self.assertRaises(ValueError):
            coach.build_request(self.dashboard, None, "问" * 501)
