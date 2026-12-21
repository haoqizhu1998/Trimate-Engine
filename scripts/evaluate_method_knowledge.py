"""Evaluate actual method context, independently of generated answers or athlete data."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from athlete_growth.adapters import method_knowledge as files
from athlete_growth.application import method_knowledge as retrieval
from athlete_growth.experience import experience_root
from athlete_growth.interfaces.host import method_knowledge as host
from athlete_growth.interfaces.host.catalog import CAPABILITY_VERSION


def _digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def _snapshot() -> tuple[dict[str, retrieval.MethodDocument], list[dict[str, str]], str]:
    documents, diagnostics = files.load_method_documents(experience_root())
    sources = {"experience/" + d.path: d for d in documents}
    return sources, diagnostics, _digest(([(k, v.sha256) for k, v in sources.items()], diagnostics))


def _matches(citation: dict[str, Any], reference: dict[str, Any]) -> bool:
    if citation["path"] != reference["path"]:
        return False
    target = reference.get("heading_contains", "")
    return not target or any(target in heading for heading in citation["verified_headings"])


def evaluate(dataset: dict[str, Any], plans: dict[str, Any] | None = None) -> dict[str, Any]:
    started = time.perf_counter()
    cases = dataset.get("cases")
    if not dataset.get("version") or not isinstance(cases, list) or not cases:
        raise ValueError("a versioned nonempty evaluation dataset is required")
    ids = [case.get("id") for case in cases]
    if any(not isinstance(i, str) or not i for i in ids) or len(ids) != len(set(ids)):
        raise ValueError("evaluation IDs must be unique nonempty strings")
    if plans is not None and set(plans) != set(ids):
        raise ValueError("plans must cover exactly the frozen questions")
    sources, diagnostics, corpus = _snapshot()
    modules = [files, retrieval, host]
    implementation = {
        m.__name__: hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest() for m in modules
    }
    dataset_digest, plans_digest = _digest(dataset), _digest(plans)
    results = []
    for case in cases:
        expected = case.get("expected", [])
        if not isinstance(expected, list):
            raise ValueError("expected must be a list of product references")
        for reference in expected:
            document = sources.get(reference["path"])
            if document is None or not any(
                reference.get("heading_contains", "") in heading
                for _, _, heading in retrieval._heading_rows(document)
            ):
                raise ValueError("annotated method source or heading does not exist")
        plan = plans[case["id"]] if plans is not None else {}
        if plans is not None and plan.get("original_query") != case["query"]:
            raise ValueError("plan must retain the exact original question")
        if set(plan) - {"original_query", "related_queries", "topic", "reason"}:
            raise ValueError("unsupported plan field")
        related = plan.get("related_queries", [])
        if not isinstance(related, list):
            raise ValueError("related queries must be a list")
        result = host.method_context(
            case["query"], related_queries=tuple(related), topic=plan.get("topic")
        )
        if result["status"] not in {"ready", "no_match"}:
            raise ValueError("method context unavailable or incomplete during evaluation")
        citations = result["citations"]
        assert isinstance(citations, list)
        context = result["context_text"]
        budget = result["budget"]
        if (
            not isinstance(context, str)
            or not isinstance(budget, dict)
            or budget.get("unit") != "characters"
            or budget.get("used") != len(context)
            or type(budget.get("limit")) is not int
            or len(context) > budget["limit"]
        ):
            raise ValueError("actual context budget is inconsistent")
        for citation in citations:
            document = sources.get(citation["path"])
            if document is None or citation["sha256"] != document.sha256:
                raise ValueError("source changed during evaluation")
            lines = document.text.splitlines()
            start, end = citation["line_start"], citation["line_end"]
            if (
                type(start) is not int
                or type(end) is not int
                or not 1 <= start <= end <= len(lines)
            ):
                raise ValueError("invalid citation source range")
            text = "\n".join(lines[start - 1 : end]).rstrip()
            if not text.strip() or text not in context:
                raise ValueError("citation was not included in the actual context")
            complete_ranges = {(s.start, s.end) for s in retrieval._sections(document)}
            complete_ranges.add((1, len(lines)))
            if (start, end) not in complete_ranges or not any(
                line.strip() and not line.lstrip().startswith("#")
                for line in lines[start - 1 : end]
            ):
                raise ValueError("citation must contain a complete section with body")
            rows = retrieval._heading_rows(document)
            actual = [
                heading
                for line, _, heading in rows
                if start <= line + 1 <= end
            ]
            declared = citation.get("covered_headings", [])
            if (
                not isinstance(declared, list)
                or any(not isinstance(h, str) for h in declared)
                or not set(declared) <= set(actual)
            ):
                raise ValueError("claimed heading was not inside the actual citation range")
            verified = []
            for index, (line, level, heading) in enumerate(rows):
                stop = next(
                    (following for following, depth, _ in rows[index + 1 :] if depth <= level),
                    len(lines),
                )
                if start <= line + 1 and stop <= end and any(
                    value.strip() and not value.lstrip().startswith("#")
                    for value in lines[line + 1 : stop]
                ):
                    verified.append(heading)
            citation["verified_headings"] = verified
        ranks = [
            rank for rank, c in enumerate(citations, 1) if any(_matches(c, r) for r in expected)
        ]
        contract = (
            result["usage"] == "method_reference_only"
            and result["uses_personal_data"] is False
            and result["saved"] is False
            and result["execution_performed"] is False
            and all(c["source_kind"] == "product_method_reference" for c in citations)
        )
        results.append(
            {
                "id": case["id"],
                "query": case["query"],
                "plan": plan,
                "status": result["status"],
                "expected": expected,
                "citations": citations,
                "target_hit": int(bool(ranks)) if expected else None,
                "target_recall": sum(any(_matches(c, r) for c in citations) for r in expected)
                / len(expected)
                if expected
                else None,
                "target_rr": 1 / ranks[0] if ranks else 0 if expected else None,
                "boundary_contract_pass": contract if not expected else None,
                "context_digest": _digest(result["context_text"]),
                "budget": result["budget"],
                "query_count": len(result["retrieval_queries"]),
                "omitted": result["omitted"],
            }
        )
    if (
        _snapshot()[2] != corpus
        or _digest(dataset) != dataset_digest
        or _digest(plans) != plans_digest
        or any(
            hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest() != implementation[m.__name__]
            for m in modules
        )
    ):
        raise ValueError("evaluation inputs or implementation changed")
    positives = [r for r in results if r["expected"]]
    boundaries = [r for r in results if not r["expected"]]
    return {
        "version": 1,
        "generated_at": datetime.now(UTC).isoformat(),
        "pipeline": "host_planned" if plans is not None else "fixed_retriever",
        "capability_version": CAPABILITY_VERSION,
        "dataset_digest": dataset_digest,
        "plans_digest": plans_digest if plans is not None else None,
        "corpus_digest": corpus,
        "implementation": implementation,
        "diagnostics": diagnostics,
        "positive_cases": len(positives),
        "boundary_cases": len(boundaries),
        "metrics": {
            name: sum(r[field] for r in positives) / len(positives) if positives else None
            for name, field in [
                ("target_hit_rate", "target_hit"),
                ("target_recall", "target_recall"),
                ("target_mrr", "target_rr"),
            ]
        },
        "boundary_contract_pass_rate": sum(r["boundary_contract_pass"] for r in boundaries)
        / len(boundaries)
        if boundaries
        else None,
        "boundary_scope": (
            "Tool reference role and no personal data or action; NOT model refusal quality."
        ),
        "answer_quality": "not_evaluated",
        "business_effect": "not_evaluated",
        "cost": {
            "queries": sum(r["query_count"] for r in results),
            "wall_ms": round((time.perf_counter() - started) * 1000, 3),
            "host_planning_cost": "not_metered",
        },
        "cases": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--plans", type=Path)
    args = parser.parse_args()
    try:
        result = evaluate(
            json.loads(args.dataset.read_text()),
            json.loads(args.plans.read_text()) if args.plans else None,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({"status": "error", "message": str(error)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
