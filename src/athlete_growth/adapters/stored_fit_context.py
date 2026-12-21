"""Verify private cached FIT bytes before exposing parsed context to analysis."""

from __future__ import annotations

import hashlib
from pathlib import Path

from athlete_growth.adapters.garmin_fit_context import extract_fit_context
from athlete_growth.domain.records import CanonicalRecord


class StoredFitContextReader:
    def __init__(self, raw_dir: Path) -> None:
        self.raw_dir = raw_dir

    def read(self, record: CanonicalRecord) -> dict[str, object]:
        digest = record.data.get("original_fit_zip_sha256")
        if not isinstance(digest, str) or len(digest) != 64:
            return {}
        if any(character not in "0123456789abcdef" for character in digest):
            return {}
        root = self.raw_dir.resolve()
        for evidence in record.evidence:
            if evidence.source not in {"garmin-cn", "garmin-global"}:
                continue
            path = root / evidence.source / "assets" / digest[:2] / f"{digest}.zip"
            if not path.resolve().is_relative_to(root) or not path.is_file():
                continue
            try:
                if path.stat().st_size > 128 * 1024 * 1024:
                    continue
                content = path.read_bytes()
            except OSError:
                continue
            if hashlib.sha256(content).hexdigest() != digest:
                continue
            context = extract_fit_context(content)
            if context.get("windows") or context.get("analysis_intervals"):
                return {**context, "source": evidence.source}
        return {}
