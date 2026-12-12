"""Guard source dependencies, including relative and type-only imports."""

import ast
import unittest
from importlib.util import resolve_name
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "src" / "athlete_growth"


def imports(path: Path):
    package = ".".join(path.parent.relative_to(ROOT.parent).parts)
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            for item in node.names:
                yield node.lineno, item.name
        elif isinstance(node, ast.ImportFrom):
            base = resolve_name("." * node.level + (node.module or ""), package)
            for item in node.names:
                yield node.lineno, f"{base}.{item.name}"


class ArchitectureTests(unittest.TestCase):
    def test_core_imports_point_inward(self):
        allowed = {
            "domain": {"domain"},
            "ports": {"domain", "ports"},
            "application": {"domain", "ports", "application"},
        }
        errors = []
        for layer, dependencies in allowed.items():
            for path in sorted((ROOT / layer).rglob("*.py")):
                for line, name in imports(path):
                    package, _, module = name.partition(".")
                    if package == "sqlite3" or (
                        package == "athlete_growth" and module.split(".")[0] not in dependencies
                    ):
                        errors.append(f"{path.relative_to(ROOT)}:{line} imports {name}")
        self.assertEqual([], errors)

    def test_session_calculations_do_not_load_stores_or_depend_on_the_facade(self):
        folder = ROOT / "application" / "performance"
        for path in sorted(folder.glob("*.py")):
            if path.name in {"__init__.py", "service.py"}:
                continue
            for line, name in imports(path):
                if name.startswith("athlete_growth."):
                    self.assertTrue(
                        name.startswith(
                            ("athlete_growth.domain.", "athlete_growth.application.performance.")
                        )
                        and not name.startswith("athlete_growth.application.performance.service."),
                        f"{path.name}:{line} imports {name}",
                    )
