from __future__ import annotations

import importlib
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from athlete_growth.interfaces.cli import main as cli
from athlete_growth.interfaces.mcp import server


class MethodKnowledgeMCPTests(unittest.TestCase):
    def setUp(self) -> None:
        self.assertIn("get_method_context", {item["name"] for item in server.tool_catalog()})
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "private-uninitialized"

    def call(self, arguments):
        reply = server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "get_method_context", "arguments": arguments},
            },
            self.home,
        )
        assert reply is not None
        return reply["result"]

    def test_reference_tool_is_read_only_and_needs_no_personal_profile(self) -> None:
        spec = next(s for s in server.tool_catalog() if s["name"] == "get_method_context")
        self.assertTrue(spec["annotations"]["readOnlyHint"])
        result = self.call({"query": "HRV", "topic": "recovery", "max_chars": 6000})
        self.assertFalse(result.get("isError", False))
        content = result["structuredContent"]
        self.assertEqual(content["status"], "ready")
        self.assertEqual(content["usage"], "method_reference_only")
        self.assertFalse(content["uses_personal_data"])
        self.assertLessEqual(len(content["context_text"]), 6000)
        self.assertFalse(self.home.exists())

    def test_model_cannot_select_file_user_or_increase_unbounded_work(self) -> None:
        for arguments in [
            {"query": "HRV", "path": "/private/synthetic-secret"},
            {"query": "HRV", "athlete_id": "another-user"},
            {"query": 123},
            {"query": "HRV", "max_chars": True},
            {"query": "HRV", "related_queries": ["a", "b", "c", "d"]},
            {"query": "HRV", "topic": "../../private"},
        ]:
            with self.subTest(arguments=arguments):
                self.assertTrue(self.call(arguments)["isError"])
        self.assertFalse(self.home.exists())

    def test_cli_does_not_construct_a_private_registry(self) -> None:
        self.assertIn("method-context", cli._build_parser().format_help())
        output = StringIO()
        with (
            patch.object(cli, "ProfileRegistry", side_effect=AssertionError("private access")),
            redirect_stdout(output),
        ):
            code = cli.main(["method-context", "--query", "HRV", "--topic", "recovery"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue())["status"], "ready")

    def test_source_change_discards_prepared_reference(self) -> None:
        host = importlib.import_module("athlete_growth.interfaces.host.method_knowledge")
        root = Path(self.tmp.name) / "methods"
        source = root / "docs/hrv-recovery-methodology.md"
        source.parent.mkdir(parents=True)
        source.write_text("# 恢复\n\n## HRV\n\n原方法条件。\n")
        original = host.prepare_method_context

        def edit(*args, **kwargs):
            result = original(*args, **kwargs)
            source.write_text("# changed\n")
            return result

        with (
            patch.object(host, "experience_root", return_value=root),
            patch.object(host, "prepare_method_context", side_effect=edit),
        ):
            result = host.method_context("HRV")
        self.assertEqual(result["status"], "source_changed")
        self.assertEqual(result["citations"], [])
        self.assertNotIn("原方法条件", result["context_text"])
