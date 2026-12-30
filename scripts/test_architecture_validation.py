#!/usr/bin/env python3
"""Negative tests proving validate_diagrams.py catches broken architecture artifacts."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate_diagrams  # noqa: E402


def _make_valid_fixture(root: Path) -> Path:
    arch = root / "docs" / "architecture"
    for d in ("model", "source/structurizr_exports", "evidence", "generated/svg", "generated/png"):
        (arch / d).mkdir(parents=True, exist_ok=True)

    (root / "real.py").write_text("x = 1\n", encoding="utf-8")
    (arch / "model" / "workspace.dsl").write_text("workspace {}\n", encoding="utf-8")
    (arch / "model" / "architecture.json").write_text(
        json.dumps(
            {
                "summary": {
                    "compose_services": 1,
                    "frontend_routes": 1,
                    "api_v1_routers": 1,
                    "db_model_modules": 1,
                },
                "runtime": {},
                "frontend": {},
                "backend": {},
                "ci_cd": [],
            }
        ),
        encoding="utf-8",
    )
    (arch / "evidence" / "traceability.json").write_text(
        json.dumps({"components": [{"id": "c1", "evidence": ["real.py"]}]}),
        encoding="utf-8",
    )
    (arch / "evidence" / "frontend_lib_dependencies.json").write_text(
        json.dumps({"files_analyzed": 5, "internal_edges": 3}),
        encoding="utf-8",
    )
    (arch / "evidence" / "db_schema_summary.json").write_text(
        json.dumps({"total_tables": 10, "total_foreign_keys": 12}),
        encoding="utf-8",
    )
    (arch / "source" / "demo.drawio").write_text("<mxfile></mxfile>", encoding="utf-8")
    (arch / "generated" / "svg" / "demo.svg").write_bytes(b"x" * 600)
    (arch / "generated" / "png" / "demo.png").write_bytes(b"x" * 600)
    for i in range(4):
        (arch / "source" / "structurizr_exports" / f"v{i}.puml").write_text("@startuml\n@enduml\n", encoding="utf-8")
    return arch


def main() -> int:
    passed = 0
    total = 0

    def check(name: str, fn) -> None:
        nonlocal passed, total
        total += 1
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            arch = _make_valid_fixture(root)
            fn(root, arch)
            errors, _ = validate_diagrams.validate(arch, repo_root=root)
            if name == "baseline_valid":
                ok = len(errors) == 0
            else:
                ok = len(errors) > 0
            status = "PASS" if ok else "FAIL"
            print(f"  [{status}] {name} (errors={len(errors)})")
            if ok:
                passed += 1

    print("=== ARCHITECTURE VALIDATOR NEGATIVE TESTS ===")
    check("baseline_valid", lambda r, a: None)
    check("missing_workspace_dsl", lambda r, a: (a / "model" / "workspace.dsl").unlink())
    check(
        "missing_evidence_path",
        lambda r, a: (a / "evidence" / "traceability.json").write_text(
            json.dumps({"components": [{"id": "c1", "evidence": ["does_not_exist.py"]}]}),
            encoding="utf-8",
        ),
    )
    check(
        "zero_file_frontend_deps",
        lambda r, a: (a / "evidence" / "frontend_lib_dependencies.json").write_text(
            json.dumps({"files_analyzed": 0, "internal_edges": 0}),
            encoding="utf-8",
        ),
    )
    check(
        "zero_table_db_summary",
        lambda r, a: (a / "evidence" / "db_schema_summary.json").write_text(
            json.dumps({"total_tables": 0, "total_foreign_keys": 0}),
            encoding="utf-8",
        ),
    )
    check(
        "invalid_drawio_xml",
        lambda r, a: (a / "source" / "demo.drawio").write_text("<mxfile><broken>", encoding="utf-8"),
    )
    check(
        "tiny_corrupt_png",
        lambda r, a: (a / "generated" / "png" / "demo.png").write_bytes(b"tiny"),
    )
    print(f"Total: {total} | Passed: {passed} | Failed: {total - passed}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
