"""The running method must be retrievable through the actual public MCP facade."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from athlete_growth.interfaces.mcp import server


class AerobicMethodContextTests(unittest.TestCase):
    def test_current_aerobic_core_method_is_retrieved_without_private_profile(self):
        with TemporaryDirectory() as tmp:
            home = Path(tmp) / "uninitialized-vault"
            response = server.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "get_method_context",
                        "arguments": {
                            "query": "有氧持续跑的三项核心判断：强度控制、过程稳定性、后程耐力维持",
                            "topic": "analysis",
                            "max_chars": 12000,
                            "limit": 5,
                        },
                    },
                },
                home,
            )
            self.assertIsNotNone(response)
            result = response["result"]
            self.assertFalse(result.get("isError", False))
            content = result["structuredContent"]
            self.assertEqual(content["status"], "ready")
            self.assertIn(
                "experience/docs/aerobic-continuous-run-analysis.md",
                {c["path"] for c in content["citations"]},
            )
            self.assertIn("同等优先", content["context_text"])
            self.assertFalse(content["uses_personal_data"])
            self.assertFalse(home.exists())
