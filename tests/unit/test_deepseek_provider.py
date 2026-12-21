from __future__ import annotations

import json
import unittest
from dataclasses import replace
from decimal import Decimal
from unittest.mock import Mock, patch

from athlete_growth.adapters.ai.deepseek import DEFAULT_MODEL, DeepSeekError, DeepSeekProvider
from athlete_growth.application.ai.router import ModelConsent, ModelRouter, RoutingPolicy
from athlete_growth.ports.model_provider import ModelRequest

_REQUEST = ModelRequest("请说明数据局限。", "摘要", ("local-evidence",), "low")
_USAGE = {"prompt_tokens": 21, "completion_tokens": 7, "total_tokens": 28}
_CHOICE = {
    "message": {"role": "assistant", "content": "  分析  ", "reasoning_content": "discard"},
    "finish_reason": "stop",
}
_RESULT = {"choices": [_CHOICE], "usage": {**_USAGE, "unrelated": "discard"}}
_HTTP = "athlete_growth.adapters.ai.deepseek.HTTPSConnection"


class DeepSeekProviderTests(unittest.TestCase):
    def test_text_and_usage_stay_with_the_same_call(self) -> None:
        transport = Mock(return_value=_RESULT)
        provider = DeepSeekProvider(api_key="test-only", transport=transport)
        capabilities = provider.capabilities()
        self.assertTrue(capabilities.external)
        self.assertFalse(capabilities.structured_output)
        self.assertNotIn("test-only", repr(provider))
        self.assertTrue(provider.healthcheck())
        transport.assert_not_called()
        response = provider.generate(_REQUEST)
        self.assertEqual((response.provider, response.model), ("deepseek", "deepseek-flash"))
        self.assertEqual(response.text, "分析")
        self.assertEqual(response.evidence_ids, _REQUEST.evidence_ids)
        self.assertEqual(response.data, {"usage": _USAGE})
        self.assertNotIn("discard", repr(response))
        transport.assert_called_once_with(
            "https://api.deepseek.com/chat/completions",
            {"Authorization": "Bearer test-only"},
            {
                "model": DEFAULT_MODEL,
                "thinking": {"type": "disabled"},
                "messages": [
                    {"role": "system", "content": _REQUEST.system},
                    {"role": "user", "content": _REQUEST.user},
                ],
                "max_tokens": 800,
                "stream": False,
            },
        )
        transport.return_value = {"choices": [_CHOICE]}
        second, usage = provider.generate_with_usage(_REQUEST)
        self.assertEqual(usage, {})
        self.assertEqual(second.data, {"usage": {}})
        self.assertEqual(response.data, {"usage": _USAGE})

    def test_cost_estimate_is_usd_and_respects_token_budget(self) -> None:
        provider = DeepSeekProvider(api_key="test-only", transport=Mock(return_value=_RESULT))
        size = len((_REQUEST.system + _REQUEST.user).encode()) + 64
        expected = (size * Decimal("0.30") + 800 * Decimal("1.20")) / 1_000_000
        self.assertEqual(provider.estimate_cost(_REQUEST), expected)
        self.assertEqual(provider.generate(_REQUEST).estimated_cost, Decimal("0.0000147"))

    def test_router_applies_consent_and_budget_before_post_and_preserves_usage(self) -> None:
        transport = Mock(return_value=_RESULT)
        router = ModelRouter([DeepSeekProvider(api_key="test-only", transport=transport)])
        allowed = RoutingPolicy(Decimal("0.01"), "minimized")
        for consent, policy in (
            (False, allowed),
            (True, RoutingPolicy(Decimal("0.01"), "local_only")),
            (True, RoutingPolicy(Decimal("0"), "minimized")),
        ):
            result = router.generate(_REQUEST, consent=ModelConsent(consent), policy=policy)
            self.assertEqual(result.provider, "offline-rules")
        transport.assert_not_called()
        request = replace(_REQUEST, max_output_tokens=1500)
        result = router.generate(request, consent=ModelConsent(True), policy=allowed)
        self.assertEqual(transport.call_args.args[2]["max_tokens"], 800)
        self.assertEqual(result.data, {"usage": _USAGE})
        transport.assert_called_once()

    def test_invalid_inputs_fail_before_transport(self) -> None:
        transport = Mock()
        for key in ("", "  ", "test\r\nX: 1", "invalid key"):
            with self.assertRaises(DeepSeekError):
                DeepSeekProvider(api_key=key, transport=transport)
        provider = DeepSeekProvider(api_key="test-only", transport=transport)
        for request in (
            replace(_REQUEST, structured_schema={"type": "object"}),
            replace(_REQUEST, max_output_tokens=0),
            replace(_REQUEST, max_output_tokens=393_217),
        ):
            with self.assertRaises(DeepSeekError):
                provider.generate(request)
        transport.assert_not_called()

    def test_partial_answers_and_invalid_usage_are_not_treated_as_success(self) -> None:
        for result in (
            {"choices": []},
            {"choices": ["invalid"]},
            {"choices": [{"message": {"content": "test-only"}}]},
            {"choices": [{**_CHOICE, "finish_reason": "length"}]},
            {"choices": [{**_CHOICE, "finish_reason": "content_filter"}]},
            {"choices": [{**_CHOICE, "message": {"role": "assistant", "content": " "}}]},
            {"choices": [{**_CHOICE, "message": {"role": "assistant", "content": None}}]},
            {"choices": [{**_CHOICE, "message": {"role": "assistant", "content": "test-only"}}]},
            {**_RESULT, "usage": {**_USAGE, "total_tokens": 22}},
            {**_RESULT, "usage": {**_USAGE, "prompt_tokens": True}},
            {**_RESULT, "usage": {**_USAGE, "completion_tokens": -1}},
        ):
            provider = DeepSeekProvider(api_key="test-only", transport=Mock(return_value=result))
            with self.assertRaises(DeepSeekError) as catch:
                provider.generate(_REQUEST)
            self.assertNotIn("test-only", str(catch.exception))

    def test_https_request_is_bounded(self) -> None:
        with patch(_HTTP) as factory:
            connection = factory.return_value
            reply = connection.getresponse.return_value
            reply.status = 200
            reply.read.return_value = json.dumps(_RESULT).encode()
            response = DeepSeekProvider(api_key="test-only").generate(_REQUEST)
        self.assertEqual(response.text, "分析")
        self.assertEqual(factory.call_args.args, ("api.deepseek.com",))
        self.assertGreater(factory.call_args.kwargs["timeout"], 0)
        self.assertEqual(connection.request.call_args.args[:2], ("POST", "/chat/completions"))
        self.assertEqual(
            connection.request.call_args.kwargs["headers"]["Authorization"], "Bearer test-only"
        )
        self.assertGreater(reply.read.call_args.args[0], 0)
        connection.close.assert_called_once()

    def test_no_redirect_or_retry_and_no_sensitive_errors(self) -> None:
        for status, message in (
            (301, "重定向"),
            (307, "重定向"),
            (401, "密钥"),
            (402, "余额"),
            (429, "频繁"),
            (503, "暂时"),
        ):
            with patch(_HTTP) as factory:
                connection = factory.return_value
                reply = connection.getresponse.return_value
                reply.status = status
                reply.read.return_value = b"test-only"
                with self.assertRaisesRegex(DeepSeekError, message) as catch:
                    DeepSeekProvider(api_key="test-only").generate(_REQUEST)
                self.assertNotIn("test-only", str(catch.exception))
                reply.read.assert_not_called()
                connection.request.assert_called_once()
                connection.close.assert_called_once()

    def test_invalid_http_bodies_and_timeouts_are_sanitized(self) -> None:
        for body in (b"test-only", b"[]", b" " * 2_000_000 + json.dumps(_RESULT).encode()):
            with patch(_HTTP) as factory:
                reply = factory.return_value.getresponse.return_value
                reply.status = 200
                reply.read.return_value = body
                with self.assertRaises(DeepSeekError) as catch:
                    DeepSeekProvider(api_key="test-only").generate(_REQUEST)
                self.assertNotIn("test-only", str(catch.exception))
        for exc in (TimeoutError("test-only"), ConnectionError("test-only")):
            transport = Mock(side_effect=exc)
            provider = DeepSeekProvider(api_key="test-only", transport=transport)
            with self.assertRaises(DeepSeekError) as catch:
                provider.generate(_REQUEST)
            self.assertNotIn("test-only", str(catch.exception))
            transport.assert_called_once()
