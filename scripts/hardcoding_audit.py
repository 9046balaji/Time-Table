"""Inventory likely tenant-specific literals in first-party Python source.

This is a candidate finder, not a policy engine: protocol values, examples and
approved legacy adapters need human review. High-confidence unsafe patterns are
enforced separately by the custom Semgrep rules.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON_ROOTS = (ROOT / "backend" / "app", ROOT / "backend" / "solver", ROOT / "backend" / "parser", ROOT / "backend" / "tasks", ROOT / "backend" / "alembic", ROOT / "scripts")
EXCLUDED_PARTS = {"tests", "test", "__pycache__", ".quality", "node_modules"}
INSTITUTIONAL_TEXT = re.compile(
    r"(?:\bAIML\b|\bACSE\b|\bVFSTR\b|\bAFTF(?:[- ]?\d+)?\b|\bBlock[- ](?:VI|V|IV)\b|"
    r"\b(?:I|II|III|IV)\s+(?:AIML|CSBS|IOT|DS|CSE|ACSE)(?:-[A-Z])?\b)",
    re.IGNORECASE,
)
SCOPED_NAME = re.compile(r"(?:institution|tenant|department|branch|section|room|version).*(?:id|code|name)$", re.I)


class LiteralVisitor(ast.NodeVisitor):
    def __init__(self, relpath: str):
        self.relpath = relpath
        self.findings: list[dict[str, object]] = []
        self.targets: list[str] = []

    def visit_Constant(self, node: ast.Constant) -> None:
        if isinstance(node.value, str) and INSTITUTIONAL_TEXT.search(node.value):
            self.findings.append({"kind": "institutional_text", "value": node.value[:100], "line": node.lineno})
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._defaults(node.args, node.lineno)
        self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef

    def _defaults(self, args: ast.arguments, line: int) -> None:
        positional = [*args.posonlyargs, *args.args]
        for arg, default in zip(positional[-len(args.defaults):] if args.defaults else [], args.defaults):
            if SCOPED_NAME.search(arg.arg) and isinstance(default, ast.Constant):
                self.findings.append({"kind": "scoped_parameter_default", "name": arg.arg, "value": default.value, "line": line})
        for arg, default in zip(args.kwonlyargs, args.kw_defaults):
            if default is not None and SCOPED_NAME.search(arg.arg) and isinstance(default, ast.Constant):
                self.findings.append({"kind": "scoped_parameter_default", "name": arg.arg, "value": default.value, "line": line})


def scan() -> dict[str, object]:
    files = [p for root in PYTHON_ROOTS if root.exists() for p in root.rglob("*.py") if not EXCLUDED_PARTS.intersection(p.parts)]
    findings: list[dict[str, object]] = []
    syntax_errors: list[dict[str, object]] = []
    for path in sorted(set(files)):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (OSError, SyntaxError) as exc:
            syntax_errors.append({"file": path.relative_to(ROOT).as_posix(), "error": str(exc)})
            continue
        relpath = path.relative_to(ROOT).as_posix()
        visitor = LiteralVisitor(relpath)
        visitor.visit(tree)
        findings.extend({"file": relpath, **finding} for finding in visitor.findings)
    return {"scanner": "python-ast-candidate-inventory", "files_scanned": len(files), "finding_count": len(findings), "findings": findings, "syntax_errors": syntax_errors}


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    mode = sys.argv[1] if len(sys.argv) > 1 else "python"
    if mode != "python":
        raise SystemExit(f"unsupported mode: {mode}")
    result = scan()
    print(json.dumps(result, ensure_ascii=False))
    raise SystemExit(1 if result["syntax_errors"] else 0)
