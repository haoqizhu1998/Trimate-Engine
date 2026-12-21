"""Read only the offline reference cartography from the legacy atlas."""
from __future__ import annotations

import json
from pathlib import Path


def basemap(path: Path | None) -> dict:
    """Old run geometry, date filters and scripts must never drive the active map."""
    if path is not None:
        try:
            with path.open(encoding="utf-8") as source:
                for line in source:
                    if line.startswith("const data="):
                        doc = json.loads(line.removeprefix("const data=").strip().rstrip(";"))
                        return {
                            field: doc[field] for field in ("base", "regions", "overview")
                            if isinstance(doc.get(field), dict)
                        }
        except (OSError, ValueError, AttributeError, RecursionError):
            pass
    return {}
