"""Fresh local setup must be explicit, profile-bound and safe on retry."""

import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from athlete_growth.adapters.storage import ProfileRegistry
from athlete_growth.interfaces.cli import main as cli
from athlete_growth.interfaces.web.api import Problem
from athlete_growth.interfaces.web.server import LocalServer, open_app

_FORM = {"name": "模拟昵称", "timezone": "Asia/Shanghai", "consent": True}


class FirstRunTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())) / "private"
        self.server = self.enterContext(LocalServer(open_app(self.home, None)))
        self.key = self.server.app.access
        thread = Thread(target=self.server.serve_forever, args=(.01,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(self.server.shutdown)

    def call(self, path, body=None, **headers):
        http = HTTPConnection("127.0.0.1", self.server.server_port, timeout=4)
        try:
            http.request("POST" if body is not None else "GET", "/api/" + path,
                         None if body is None else json.dumps(body), {
                             "X-Trimate-Session": self.key, "Origin": self.server.origin,
                             "Content-Type": "application/json", **headers,
                         })
            response = http.getresponse()
            return response.status, json.loads(response.read())
        finally:
            http.close()

    def test_uninitialized_does_not_touch_disk_or_allow_other_actions(self):
        self.assertEqual(self.call("status"), (200, {"setup": True}))
        self.assertEqual(self.call("dashboard")[0], 409)
        self.assertEqual(self.call("workbench", {})[0], 409)
        self.assertEqual(self.call("setup", _FORM, Origin="null")[0], 403)
        self.assertEqual(self.call("setup", _FORM, **{"X-Trimate-Session": ""})[0], 401)
        for bad in ({"name": " "}, {"timezone": "Mars/Test"}, {"consent": 1}, {"file": "x"}):
            self.assertEqual(self.call("setup", {**_FORM, **bad})[0], 400)
        self.assertFalse(self.home.exists())

    def test_confirm_once_and_open_normal_application(self):
        self.home.mkdir()
        with ThreadPoolExecutor(2) as pool:
            states = list(pool.map(lambda _: self.call("setup", _FORM)[0], range(2)))
        self.assertEqual(sorted(states), [200, 409])
        self.assertEqual(len(ProfileRegistry(self.home / "config.toml").profile_ids()), 1)
        self.assertEqual(self.call("dashboard")[1]["activities"], [])
        self.assertEqual(self.call("personal")[1]["profile"]["display_name"], _FORM["name"])
        self.assertNotIn("setup", self.call("status")[1])
        self.assertEqual(self.call("setup", _FORM)[0], 409)
        app = open_app(self.home, None)
        self.assertEqual(app.subject, self.server.app.subject)

    def test_never_take_over_a_directory_with_files(self):
        self.home.mkdir()
        marker = self.home / "other"
        marker.write_text("test")
        self.assertEqual(self.call("setup", _FORM)[0], 409)
        with self.assertRaises(Problem):
            open_app(self.home, None)
        self.assertEqual(list(self.home.iterdir()), [marker])
        self.assertEqual(marker.read_text(), "test")

    def test_first_manual_training_and_post_session_note_are_distinct(self):
        self.assertEqual(self.call("setup", _FORM)[0], 200)
        start = self.call("revision")[1]
        stamp = datetime.now(UTC).replace(microsecond=0).isoformat()

        def enter(kind, fields):
            response, preview = self.call("workbench", {
                "name": "preview_training_memory", "arguments": {
                    "kind": kind, "fields": fields, "occurred_at": stamp,
                },
            })
            self.assertEqual(response, 200)
            step = self.call("workbench", preview["next"])[1]
            self.assertTrue(step["pending"])
            if kind == "activity":
                self.assertEqual(self.call("revision")[1], start)
            done = self.call("workbench", {"token": step["token"], "consent": True})[1]
            self.assertTrue(done["result"]["saved"])
            return done["result"]["record_id"]

        activity = enter("activity", {"sport": "cycling", "duration_min": 20})
        self.assertNotEqual(self.call("revision")[1], start)
        enter("body_status", {"soreness": 2, "note": "模拟感受"})
        summary = self.call("dashboard")[1]
        self.assertEqual([item["id"] for item in summary["activities"]], [activity])
        self.assertEqual(summary["activities"][0]["sources"], ["manual"])
        self.assertFalse(summary["today"]["check_in"])
        self.assertEqual(self.call("session?id=" + activity)[0], 200)
        memory = self.call("personal")[1]["memory"]
        self.assertCountEqual([r["kind"] for r in memory], ["activity", "body_status"])

    @unittest.skipIf(os.name == "nt", "link privileges vary on Windows")
    def test_cli_does_not_replace_an_empty_link_target(self):
        from contextlib import redirect_stderr
        from io import StringIO
        from unittest.mock import patch

        self.home.mkdir()
        link = self.home.parent / "shortcut"
        link.symlink_to(self.home, target_is_directory=True)
        with patch.object(LocalServer, "serve_forever") as start, redirect_stderr(StringIO()):
            self.assertEqual(cli.main(["web", "--data-home", str(link)]), 1)
        start.assert_not_called()
        self.assertTrue(link.is_symlink())
        self.assertFalse(list(self.home.iterdir()))
