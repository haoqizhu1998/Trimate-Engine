from __future__ import annotations

import hashlib
import importlib
import importlib.util
import unittest


class MethodKnowledgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.assertIsNotNone(
            importlib.util.find_spec("athlete_growth.application.method_knowledge"),
            "missing bounded method-reference retrieval",
        )
        self.module = importlib.import_module("athlete_growth.application.method_knowledge")

    def document(self, text: str):
        return self.module.MethodDocument(
            source_id="hrv",
            path="docs/hrv.md",
            text=text,
            sha256=hashlib.sha256(text.encode()).hexdigest(),
            topics=("recovery",),
        )

    def test_returned_section_preserves_conditions_and_exact_citation(self) -> None:
        text = (
            "# 恢复说明\n\n## HRV 解释\n\n先观察夜间 HRV。\n\n### 限制\n\n"
            "不能独立判断准备度，缺少主观输入时保持未知。\n"
        )
        result = self.module.prepare_method_context([self.document(text)], "HRV")
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["usage"], "method_reference_only")
        self.assertFalse(result["uses_personal_data"])
        self.assertFalse(result["saved"])
        citation = result["citations"][0]
        self.assertEqual(citation["path"], "experience/docs/hrv.md")
        original = "\n".join(text.splitlines()[citation["line_start"] - 1 : citation["line_end"]])
        self.assertIn(original, result["context_text"])
        self.assertIn("保持未知", result["context_text"])
        self.assertEqual(citation["sha256"], hashlib.sha256(text.encode()).hexdigest())

    def test_no_match_does_not_fabricate_personal_evidence(self) -> None:
        result = self.module.prepare_method_context(
            [self.document("# 恢复\n\n## HRV\n\n这里是通用方法。\n")],
            "ZX-UNKNOWN-007",
        )
        self.assertEqual(result["status"], "no_match")
        self.assertEqual(result["citations"], [])
        self.assertFalse(result["uses_personal_data"])

    def test_budget_does_not_truncate_a_condition_into_false_evidence(self) -> None:
        result = self.module.prepare_method_context(
            [self.document("# 恢复\n\n## HRV\n\n" + "必须保留整段条件。" * 600)],
            "HRV",
            max_chars=256,
        )
        self.assertEqual(result["status"], "insufficient_budget")
        self.assertEqual(result["citations"], [])
        self.assertTrue(result["omitted"])
        self.assertLessEqual(len(result["context_text"]), 256)

    def test_host_related_query_keeps_original_question(self) -> None:
        query = "今夜起伏这件事怎么理解"
        result = self.module.prepare_method_context(
            [self.document("# 恢复\n\n## HRV\n\nHRV 仅供方法解释。\n")],
            query,
            related_queries=("HRV",),
        )
        self.assertEqual(result["query"], query)
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["retrieval_queries"], [query, "HRV"])

    def test_invalid_budget_and_excessive_rewrites_fail(self) -> None:
        docs = [self.document("# 恢复\n\nHRV\n")]
        for kwargs in [
            {"max_chars": True},
            {"limit": 0},
            {"related_queries": ("a", "b", "c", "d")},
        ]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.module.prepare_method_context(docs, "HRV", **kwargs)

    def test_short_document_keeps_conditions_in_a_separate_section(self) -> None:
        text = (
            "# 方法\n\n## HRV\n\n解释方法。\n\n## 条件\n\n需要当前报告。\n\n"
            "## 限制\n\n缺失时保持未知。\n"
        )
        result = self.module.prepare_method_context([self.document(text)], "HRV", limit=1)
        self.assertIn("缺失时保持未知", result["context_text"])
        self.assertEqual(result["citations"][0]["selection_role"], "document_context")

    def test_nested_heading_is_covered_but_fenced_examples_are_not_headings(self) -> None:
        text = (
            "# 方法\n\n## HRV\n\n方法说明。\n\n````text\n```\n## 示例标题\n````\n"
            "### 独立限制\n\n保留原始限制。\n"
        )
        result = self.module.prepare_method_context([self.document(text)], "HRV")
        headings = result["citations"][0]["covered_headings"]
        self.assertTrue(any("独立限制" in heading for heading in headings))
        self.assertFalse(any("示例标题" in heading for heading in headings))
