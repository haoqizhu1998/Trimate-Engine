from __future__ import annotations

import importlib
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path


class MethodKnowledgeFileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.assertIsNotNone(importlib.util.find_spec("athlete_growth.adapters.method_knowledge"))
        self.module = importlib.import_module("athlete_growth.adapters.method_knowledge")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / "docs/hrv-recovery-methodology.md"
        self.source.parent.mkdir()
        self.source.write_text("# 恢复方法\n\n## HRV\n\n主观输入缺失时保留未知。\n")

    def test_only_explicit_sources_are_loaded(self) -> None:
        (self.root / "private-report.md").write_text("must not be indexed")
        (self.source.parent / "training-analysis-output-v2.md").write_text("old rules")
        documents, diagnostics = self.module.load_method_documents(self.root)
        self.assertEqual([d.path for d in documents], ["docs/hrv-recovery-methodology.md"])
        self.assertTrue(diagnostics)
        self.assertNotIn("must not be indexed", str(documents))

    def test_missing_and_modified_sources_are_detected(self) -> None:
        documents, _ = self.module.load_method_documents(self.root)
        self.assertTrue(self.module.documents_unchanged(self.root, documents))
        self.source.write_text("# changed\n")
        self.assertFalse(self.module.documents_unchanged(self.root, documents))
        self.source.unlink()
        self.assertFalse(self.module.documents_unchanged(self.root, documents))

    def test_links_do_not_read_another_file(self) -> None:
        private = self.root / "private.txt"
        private.write_text("synthetic-private-value")
        self.source.unlink()
        self.source.symlink_to(private)
        documents, diagnostics = self.module.load_method_documents(self.root)
        self.assertEqual(documents, ())
        self.assertTrue(diagnostics)

    def test_hard_link_and_oversize_are_rejected(self) -> None:
        other = self.root / "other.md"
        os.link(self.source, other)
        self.assertEqual(self.module.load_method_documents(self.root)[0], ())
        other.unlink()
        self.source.write_text("x" * (self.module.MAX_SOURCE_BYTES + 1))
        self.assertEqual(self.module.load_method_documents(self.root)[0], ())
