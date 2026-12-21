"""Loopback requests against an isolated profile. The cloud transport is always fake."""

from __future__ import annotations

import json
import os
import unittest
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import Mock, patch

from athlete_growth.adapters.ai.deepseek import DeepSeekProvider
from athlete_growth.adapters.storage import ProfileRegistry, SQLiteRecordStore, VaultLayout
from athlete_growth.interfaces.web import api, records
from athlete_growth.interfaces.web.server import LocalServer

_KEY = "fixture-session-value"
_FILE = "fixture-saved-value"
_ENV = "fixture-environment-value"
_USAGE = {"prompt_tokens": 24, "completion_tokens": 7, "total_tokens": 31}


class WebServerTests(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(TemporaryDirectory()))
        self.registry = ProfileRegistry(home / "config.toml")
        self.registry.register("fixture")
        layout = VaultLayout(home, "fixture")
        SQLiteRecordStore(layout.database_file)
        self.enterContext(patch.dict(os.environ, DEEPSEEK_API_KEY=""))
        self.dashboard = self.enterContext(
            patch.object(
                records,
                "dashboard",
                return_value={
                    "date": "2025-03-01",
                    "today": {"risk": "low", "steps": 3200},
                    "activities": [],
                },
            )
        )
        self.remote = Mock(
            return_value={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": "合成解读"},
                    }
                ],
                "usage": _USAGE,
            }
        )
        self.enterContext(
            patch.object(
                api,
                "DeepSeekProvider",
                side_effect=lambda api_key: DeepSeekProvider(
                    api_key=api_key, transport=self.remote
                ),
            )
        )
        self.app = api.WebApp(home)
        self.server = self.enterContext(LocalServer(self.app))
        thread = Thread(target=self.server.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(self.server.shutdown)

    def request(self, path, body=None, *, status=200, headers=None):
        fields = {
            "Content-Type": "application/json",
            "Origin": self.server.origin,
            "X-Trimate-Session": self.app.access,
            **(headers or {}),
        }
        payload = None if body is None else json.dumps(body).encode()
        with closing(HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)) as conn:
            conn.request("GET" if body is None else "POST", path, payload, fields)
            response = conn.getresponse()
            raw = response.read().decode()
            self.assertEqual(response.status, status)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            for value in (_KEY, _FILE, _ENV, self.app.access, str(self.app.home)):
                self.assertNotIn(value, raw)
            return json.loads(raw)

    def test_loopback_session_origin_and_profile_guards(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.request("/api/dashboard", status=401, headers={"X-Trimate-Session": ""})
        self.request("/api/dashboard", status=403, headers={"Host": "unrelated.invalid"})
        self.request("/api/preview", {}, status=403, headers={"Origin": "https://other.invalid"})
        self.request("/api/preview", {}, status=403, headers={"Origin": ""})
        self.request("/api/preview", {}, status=415, headers={"Content-Type": "text/plain"})
        self.dashboard.assert_not_called()
        self.assertEqual(self.request("/api/dashboard")["today"]["steps"], 3200)
        self.registry.register("next")
        self.registry.unregister("fixture")
        self.request("/api/dashboard", status=409)
        self.dashboard.assert_called_once()
        self.remote.assert_not_called()

    def test_live_layers_and_workbench_require_the_same_private_session(self):
        for path in ("tracks", "tracks/version", "basemap", "catalog", "progress",
                     "personal", "wellness", "route-peers?id=fixture"):
            self.request(f"/api/{path}", status=401, headers={"X-Trimate-Session": ""})
        self.request("/api/workbench", {"name": "get_runtime_status"}, status=403,
                     headers={"Origin": "https://elsewhere.invalid"})
        self.request("/api/workbench", {"name": "unknown"}, status=400)
        with patch.object(self.app.tracks, "version", return_value="fixture"):
            self.assertEqual(self.request("/api/tracks/version"), {"version": "fixture"})
        with patch.object(self.app.tracks, "snapshot", return_value={"runs": []}):
            self.assertEqual(self.request("/api/tracks"), {"runs": []})
        self.assertEqual(len(self.request("/api/catalog")), 71)
        self.remote.assert_not_called()

    def test_geography_excludes_old_routes_scripts_and_unknown_fields(self):
        self.app.maps_dir = self.app.home
        self.assertEqual(self.request("/api/basemap"), {})
        source = self.app.home / "running-map.html"
        source.write_text("<script>throw new Error()</script>", encoding="utf-8")
        self.assertEqual(self.request("/api/basemap"), {})
        source.write_text(
            'const data={"base":{},"overview":{},"regions":{"city":"test"},'
            '"runs":[{"date":"2025-03-01","parts":[[12,20]]}],"secret":"ignore"};\n'
            'throw new Error()',
            encoding="utf-8",
        )
        self.assertEqual(self.request("/api/basemap"),
                         {"base": {}, "overview": {}, "regions": {"city": "test"}})

    def test_explicit_confirmation_once_and_cache_hit_without_rebilling(self):
        self.request("/api/key", {"action": "session", "key": _KEY})
        question = {"question": "今日的活动量？"}
        preview = self.request("/api/preview", question)
        token = preview["token"]
        self.request("/api/analyze", {"token": token, "consent": 1}, status=403)
        self.request("/api/analyze", {"token": "invalid", "consent": True}, status=409)
        self.remote.assert_not_called()
        confirm = {"token": token, "consent": True}
        result = self.request("/api/analyze", confirm)
        self.assertEqual(result["text"], "合成解读")
        self.assertEqual(result["usage"], _USAGE)
        self.assertFalse(result["cached"])
        _, headers, payload = self.remote.call_args.args
        self.assertEqual(headers["Authorization"], "Bearer " + _KEY)
        self.assertEqual(payload["messages"][0]["content"], preview["system"])
        self.assertEqual(json.loads(payload["messages"][1]["content"]), preview["data"])
        self.request("/api/analyze", confirm, status=409)
        self.assertTrue(self.request("/api/preview", question)["cached"])
        self.remote.assert_called_once()

    def test_new_data_new_key_or_high_risk_blocks_send(self):
        self.request("/api/key", {"action": "session", "key": _KEY})
        token = self.request("/api/preview", {})["token"]
        self.dashboard.return_value["today"]["steps"] += 1
        self.request("/api/analyze", {"token": token, "consent": True}, status=409)
        token = self.request("/api/preview", {})["token"]
        self.request("/api/key", {"action": "clear"})
        self.request("/api/analyze", {"token": token, "consent": True}, status=409)
        self.dashboard.return_value["today"]["risk"] = "high"
        self.request("/api/preview", {}, status=400)
        self.remote.assert_not_called()

    def test_failure_is_sanitized_consumes_preview_and_is_not_cached(self):
        self.request("/api/key", {"action": "session", "key": _KEY})
        token = self.request("/api/preview", {})["token"]
        confirm = {"token": token, "consent": True}
        self.remote.side_effect = TimeoutError(_KEY)
        self.assertIn("超时", self.request("/api/analyze", confirm, status=502)["error"])
        self.request("/api/analyze", confirm, status=409)
        self.assertNotEqual(self.request("/api/preview", {})["token"], token)
        self.remote.assert_called_once()
        self.dashboard.side_effect = RuntimeError(str(self.app.home))
        self.request("/api/dashboard", status=500)

    def test_key_selection_and_removal_never_return_credentials(self):
        self.assertFalse(self.request("/api/status")["configured"])
        saved = self.request("/api/key", {"action": "save", "key": _FILE})
        self.assertEqual(saved["source"], "file")
        self.assertEqual(self.app.key_file.read_text(), _FILE)
        if os.name == "posix":
            self.assertEqual(self.app.key_file.stat().st_mode & 0o077, 0)
        os.environ["DEEPSEEK_API_KEY"] = _ENV
        self.assertEqual(self.request("/api/status")["source"], "environment")
        session = self.request("/api/key", {"action": "session", "key": _KEY})
        self.assertEqual(session["source"], "session")
        result = self.request("/api/key", {"action": "clear"})
        self.assertEqual(result["source"], "environment")
        self.assertFalse(self.app.key_file.exists())
        del os.environ["DEEPSEEK_API_KEY"]
        self.assertFalse(self.request("/api/status")["configured"])
        self.remote.assert_not_called()
