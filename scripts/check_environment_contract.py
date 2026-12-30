#!/usr/bin/env python3
"""Check documented environment names against runtime/deployment references.

This checker is intentionally name-only. It reads `.env.example` keys and
source/configuration text but never opens `.env` or prints assignment values.
It uses only the Python standard library so CI can run it without app deps.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from pathlib import Path


NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")
PYTHON_CALLS = (
    re.compile(r"\bos\.getenv\(\s*['\"]([A-Z][A-Z0-9_]*)['\"]"),
    re.compile(r"\bos\.environ\.get\(\s*['\"]([A-Z][A-Z0-9_]*)['\"]"),
    re.compile(r"\benviron\.get\(\s*['\"]([A-Z][A-Z0-9_]*)['\"]"),
    re.compile(r"\benv\.get\(\s*['\"]([A-Z][A-Z0-9_]*)['\"]"),
    re.compile(r"\bos\.environ\[\s*['\"]([A-Z][A-Z0-9_]*)['\"]\s*\]"),
)
PROCESS_ENV = re.compile(r"\bprocess\.env\.([A-Z][A-Z0-9_]*)")
COMPOSE_SUBSTITUTION = re.compile(r"\$\{([A-Z][A-Z0-9_]*)")

# These are intentionally absent from the shared example because they are
# optional aliases, build metadata, or local-demo-only prefills. Each exception
# has a reason so a new omission cannot be hidden by an unexplained allowlist.
UNDOCUMENTED_EXCEPTIONS = {
    "DECISION_MODEL_BACKEND": "legacy alias for DECISION_ENGINE_BACKEND",
    "ENABLE_LEGACY_VFSTR_COHORT_PRESETS": "opt-in legacy compatibility toggle; intentionally omitted from multi-tenant .env.example",
    "ENABLE_LEGACY_VFSTR_ROOM_ALIASES": "opt-in legacy compatibility toggle; intentionally omitted from multi-tenant .env.example",
    "ENABLE_LEGACY_VFSTR_SUBJECT_ALIASES": "opt-in legacy compatibility toggle; intentionally omitted from multi-tenant .env.example",
    "GIT_COMMIT": "build metadata injected by deployment tooling",
    "LAYA_BACKEND": "legacy alias for DECISION_ENGINE_BACKEND",
    "TIMETABLE_REJECTED_CANDIDATE_DIAGNOSTIC": "optional diagnostic toggle used only by a solver request path",
}


def _read_text(path: Path) -> str:
    """Read a selected source/config file; callers never pass `.env` paths."""
    return path.read_text(encoding="utf-8", errors="replace")


def documented_names(root: Path) -> set[str]:
    example = root / ".env.example"
    if not example.is_file():
        raise FileNotFoundError(".env.example is missing")
    names: set[str] = set()
    for line in _read_text(example).splitlines():
        candidate = line.strip()
        if not candidate or candidate.startswith("#") or "=" not in candidate:
            continue
        key = candidate.split("=", 1)[0].strip()
        if NAME.fullmatch(key):
            names.add(key)
    return names


def _source_files(root: Path) -> list[Path]:
    patterns = (
        "backend/app/**/*.py",
        "backend/tasks/**/*.py",
        "backend/solver/**/*.py",
        "frontend/src/**/*.ts",
        "frontend/src/**/*.tsx",
        "frontend/src/**/*.js",
        "frontend/next.config.js",
        "docker-compose*.yml",
        "docker-compose*.yaml",
    )
    excluded = {".git", "node_modules", ".next", "__pycache__", "tests", "__tests__"}
    files = {
        path
        for pattern in patterns
        for path in root.glob(pattern)
        if path.is_file() and not excluded.intersection(path.parts)
    }
    return sorted(files)


def _pydantic_settings_names(root: Path) -> set[str]:
    config_path = root / "backend/app/core/config.py"
    if not config_path.is_file():
        return set()
    tree = ast.parse(_read_text(config_path), filename=str(config_path))
    names: set[str] = set()
    for node in tree.body:
        if not isinstance(node, ast.ClassDef) or node.name != "Settings":
            continue
        for child in node.body:
            target = child.target if isinstance(child, ast.AnnAssign) else None
            if isinstance(target, ast.Name) and NAME.fullmatch(target.id):
                names.add(target.id)
    return names


def runtime_names(root: Path) -> set[str]:
    names = _pydantic_settings_names(root)
    for path in _source_files(root):
        text = _read_text(path)
        suffix = path.suffix.lower()
        if suffix == ".py":
            for pattern in PYTHON_CALLS:
                names.update(pattern.findall(text))
        elif suffix in {".ts", ".tsx", ".js"}:
            names.update(PROCESS_ENV.findall(text))
        elif path.name.startswith("docker-compose"):
            names.update(COMPOSE_SUBSTITUTION.findall(text))
    return names


def check_contract(root: Path) -> tuple[set[str], set[str], set[str]]:
    documented = documented_names(root)
    referenced = runtime_names(root)
    missing = referenced - documented - set(UNDOCUMENTED_EXCEPTIONS)
    stale = documented - referenced
    stale_exceptions = set(UNDOCUMENTED_EXCEPTIONS) - referenced
    return missing, stale, stale_exceptions


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    root = args.root.resolve()
    try:
        missing, stale, stale_exceptions = check_contract(root)
    except (OSError, SyntaxError, FileNotFoundError) as exc:
        print(f"Environment contract check could not complete: {exc}", file=sys.stderr)
        return 2

    failed = False
    if missing:
        failed = True
        print("Runtime/deployment variables missing from .env.example:")
        for name in sorted(missing):
            print(f"  - {name}")
    if stale:
        failed = True
        print("Variables documented in .env.example without a detected consumer:")
        for name in sorted(stale):
            print(f"  - {name}")
    if stale_exceptions:
        failed = True
        print("Undocumented-variable exceptions with no detected source reference:")
        for name in sorted(stale_exceptions):
            print(f"  - {name}: {UNDOCUMENTED_EXCEPTIONS[name]}")
    if failed:
        return 1

    print(f"Environment contract OK ({len(documented_names(root))} documented names checked).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
