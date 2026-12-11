"""Profile-independent facade for public product method references."""

from __future__ import annotations

from athlete_growth.adapters.method_knowledge import (
    documents_unchanged,
    load_method_documents,
)
from athlete_growth.application.method_knowledge import POLICY, prepare_method_context
from athlete_growth.experience import experience_root


def method_context(
    query: str,
    *,
    related_queries: tuple[str, ...] = (),
    topic: str | None = None,
    max_chars: int = 12000,
    limit: int = 5,
) -> dict[str, object]:
    root = experience_root()
    documents, diagnostics = load_method_documents(root)
    result = prepare_method_context(
        documents,
        query,
        related_queries=related_queries,
        topic=topic,
        max_chars=max_chars,
        limit=limit,
    )
    result["diagnostics"] = diagnostics
    result["cache"] = "none; current product files read for each request"
    if not documents_unchanged(root, documents):
        result.update(
            status="source_changed",
            citations=[],
            context_text=POLICY,
            budget={"unit": "characters", "limit": max_chars, "used": len(POLICY)},
        )
    return result
