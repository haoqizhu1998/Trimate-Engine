from __future__ import annotations

import importlib
import importlib.util
import unittest
from unittest.mock import patch


class MethodEvaluationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.assertIsNotNone(importlib.util.find_spec("scripts.evaluate_method_knowledge"))
        self.module = importlib.import_module("scripts.evaluate_method_knowledge")
        self.dataset = {
            "version": "fixture",
            "cases": [
                {
                    "id": "one",
                    "query": "HRV",
                    "expected": [
                        {
                            "path": "experience/docs/hrv-recovery-methodology.md",
                            "heading_contains": "证据边界",
                        }
                    ],
                }
            ],
        }

    def test_actual_context_coverage_is_not_reported_as_answer_accuracy(self) -> None:
        report = self.module.evaluate(self.dataset)
        self.assertEqual(report["metrics"]["target_hit_rate"], 1)
        self.assertEqual(report["answer_quality"], "not_evaluated")
        self.assertTrue(report["cases"][0]["citations"])
        self.assertTrue(report["corpus_digest"])

    def test_reference_and_plan_must_belong_to_the_same_frozen_questions(self) -> None:
        with self.assertRaises(ValueError):
            self.module.evaluate(self.dataset, plans={})
        with self.assertRaises(ValueError):
            self.module.evaluate(
                self.dataset,
                plans={"one": {"original_query": "another question", "related_queries": ["HRV"]}},
            )
        self.dataset["cases"][0]["expected"][0]["path"] = "/private/not-a-product-source"
        with self.assertRaises(ValueError):
            self.module.evaluate(self.dataset)

    def test_title_without_section_body_cannot_receive_credit(self) -> None:
        sources, _, _ = self.module._snapshot()
        path = "experience/docs/hrv-recovery-methodology.md"
        document = sources[path]
        line, _, heading = next(
            row for row in self.module.retrieval._heading_rows(document) if "证据边界" in row[2]
        )
        result = self.module.host.method_context("HRV")
        text = document.text.splitlines()[line]
        result["context_text"] = text
        result["budget"] = {"unit": "characters", "limit": 12000, "used": len(text)}
        result["citations"] = [{
            "path": path, "sha256": document.sha256,
            "line_start": line + 1, "line_end": line + 1,
            "heading": heading, "covered_headings": [heading],
            "source_kind": "product_method_reference",
        }]
        with (
            patch.object(self.module.host, "method_context", return_value=result),
            self.assertRaises(ValueError),
        ):
            self.module.evaluate(self.dataset)

    def test_claimed_headings_outside_actual_source_range_cannot_receive_credit(self) -> None:
        sources, _, _ = self.module._snapshot()
        path = "experience/docs/hrv-recovery-methodology.md"
        document = sources[path]
        result = self.module.host.method_context("HRV")
        text = document.text.splitlines()[0]
        result["context_text"] = text
        result["budget"] = {"unit": "characters", "limit": 12000, "used": len(text)}
        result["citations"] = [
            {
                "path": path,
                "sha256": document.sha256,
                "line_start": 1,
                "line_end": 1,
                "heading": "证据边界",
                "covered_headings": ["证据边界"],
                "source_kind": "product_method_reference",
            }
        ]
        with (
            patch.object(self.module.host, "method_context", return_value=result),
            self.assertRaises(ValueError),
        ):
            self.module.evaluate(self.dataset)
