"""Read only product-owned, explicitly selected method files; never a user vault."""

from __future__ import annotations

import hashlib
import os
import stat
from collections.abc import Sequence
from pathlib import Path

from athlete_growth.application.method_knowledge import MethodDocument

MAX_SOURCE_BYTES = 256 * 1024
SOURCES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("analysis-output", "docs/training-analysis-output-v3.md", ("analysis", "execution")),
    ("aerobic-run", "docs/aerobic-continuous-run-analysis.md", ("analysis", "execution")),
    ("execution-rules", "docs/method-execution-contract.md", ("execution", "planning", "analysis")),
    (
        "endurance-method",
        "docs/endurance-training-methodology.md",
        ("analysis", "load", "planning"),
    ),
    (
        "endurance-evidence",
        "docs/endurance-training-evidence-base.md",
        ("load", "recovery", "planning", "nutrition"),
    ),
    ("hrv", "docs/hrv-recovery-methodology.md", ("recovery", "analysis")),
    ("return-to-training", "docs/return-to-training-methodology.md", ("recovery",)),
    ("fueling", "docs/fueling-methodology.md", ("nutrition",)),
    ("race-execution", "docs/race-execution-methodology.md", ("race",)),
    ("running-coach", "docs/running-coach-principles.md", ("analysis", "planning", "running_form")),
    ("sports", "docs/supported-sports.md", ("planning", "analysis")),
    ("plan-intake", "skills/training-plan/references/intake-and-data.md", ("planning",)),
    ("periodization", "skills/training-plan/references/periodization.md", ("planning",)),
    (
        "plan-safety",
        "skills/training-plan/references/adjustment-and-safety.md",
        ("planning", "load", "recovery"),
    ),
    (
        "zones",
        "skills/training-plan/references/load-and-zones.md",
        ("load", "analysis", "planning"),
    ),
    (
        "assessment-data",
        "skills/body-assessment/references/data-and-confidence.md",
        ("analysis", "recovery"),
    ),
    (
        "assessment-trends",
        "skills/body-assessment/references/metrics-and-trends.md",
        ("analysis", "load"),
    ),
    (
        "assessment-safety",
        "skills/body-assessment/references/safety-and-actions.md",
        ("recovery", "execution"),
    ),
    ("form-evidence", "docs/running-form-evidence-policy.md", ("running_form",)),
)


def _read(root: Path, relative: str) -> bytes:
    root = root.resolve()
    path = root / relative
    if (
        not path.resolve().is_relative_to(root)
        or path.resolve() != path
        or any(
            (root / Path(*Path(relative).parts[:i])).is_symlink()
            for i in range(1, len(Path(relative).parts) + 1)
        )
    ):
        raise ValueError("unsafe method source")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    flags |= getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_SOURCE_BYTES:
            raise ValueError("unsafe or oversized method source")
        data = handle.read(MAX_SOURCE_BYTES + 1)
        if len(data) > MAX_SOURCE_BYTES:
            raise ValueError("oversized method source")
        return data


def load_method_documents(root: Path) -> tuple[tuple[MethodDocument, ...], list[dict[str, str]]]:
    documents: list[MethodDocument] = []
    diagnostics: list[dict[str, str]] = []
    for source_id, path, topics in SOURCES:
        try:
            data = _read(root, path)
            documents.append(
                MethodDocument(
                    source_id,
                    path,
                    data.decode("utf-8-sig"),
                    hashlib.sha256(data).hexdigest(),
                    topics,
                )
            )
        except (OSError, ValueError) as error:
            diagnostics.append({"path": path, "reason": type(error).__name__})
    return tuple(documents), diagnostics


def documents_unchanged(root: Path, documents: Sequence[MethodDocument]) -> bool:
    for document in documents:
        try:
            if hashlib.sha256(_read(root, document.path)).hexdigest() != document.sha256:
                return False
        except (OSError, ValueError):
            return False
    return True
