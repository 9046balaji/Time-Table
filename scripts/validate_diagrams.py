#!/usr/bin/env python3
"""Validate architecture-as-code model, traceability evidence, and generated artifacts.

Independent architecture rules enforced:
  1. docs/architecture/model/workspace.dsl exists and is non-empty.
  2. docs/architecture/model/architecture.json has required keys and non-zero counts.
  3. docs/architecture/evidence/traceability.json points to existing repo paths.
  4. docs/architecture/evidence/frontend_lib_dependencies.json analyzed > 0 files & edges.
  5. docs/architecture/evidence/db_schema_summary.json has > 0 tables & foreign keys.
  6. Draw.io XML files parse cleanly.
  7. Every source diagram (*.drawio, *.mmd, *.d2, *.puml) has PNG >= 500 bytes (and SVG >= 500 bytes when present).
  8. Every *.py diagram has PNG >= 500 bytes.
  9. Structurizr exports exist (>= 4 files).

Usage:
  python scripts/validate_diagrams.py [--arch-dir <path>]
"""
from __future__ import annotations

import argparse
import json
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MIN_ARTIFACT_BYTES = 500


def validate(arch_dir: Path, repo_root: Path = REPO_ROOT) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    model_dir = arch_dir / "model"
    source_dir = arch_dir / "source"
    evidence_dir = arch_dir / "evidence"
    out_svg = arch_dir / "generated" / "svg"
    out_png = arch_dir / "generated" / "png"

    dsl = model_dir / "workspace.dsl"
    if not dsl.exists() or dsl.stat().st_size == 0:
        errors.append("Missing or empty model/workspace.dsl")

    arch_json = model_dir / "architecture.json"
    if not arch_json.exists():
        errors.append("Missing model/architecture.json")
    else:
        data = json.loads(arch_json.read_text(encoding="utf-8"))
        for key in ("summary", "runtime", "frontend", "backend", "ci_cd"):
            if key not in data:
                errors.append(f"architecture.json missing key: {key}")
        summary = data.get("summary", {})
        for count_key in ("compose_services", "frontend_routes", "api_v1_routers", "db_model_modules"):
            if int(summary.get(count_key, 0)) <= 0:
                errors.append(f"architecture.json summary.{count_key} must be > 0")

    trace_file = evidence_dir / "traceability.json"
    if not trace_file.exists():
        errors.append("Missing evidence/traceability.json")
    else:
        trace = json.loads(trace_file.read_text(encoding="utf-8"))
        comps = trace.get("components", [])
        if not comps:
            errors.append("traceability.json contains zero components")
        for comp in comps:
            cid = comp.get("id", "<unknown>")
            ev_list = comp.get("evidence", [])
            if not ev_list:
                errors.append(f"Component {cid} has no evidence paths")
            for ev in ev_list:
                if not (repo_root / ev).exists():
                    errors.append(f"Traceability evidence path missing for {cid}: {ev}")

    fe_deps = evidence_dir / "frontend_lib_dependencies.json"
    if not fe_deps.exists():
        errors.append("Missing evidence/frontend_lib_dependencies.json")
    else:
        fe = json.loads(fe_deps.read_text(encoding="utf-8"))
        if int(fe.get("files_analyzed", 0)) <= 0:
            errors.append("frontend_lib_dependencies.json analyzed 0 files")
        if int(fe.get("internal_edges", 0)) <= 0:
            errors.append("frontend_lib_dependencies.json found 0 internal edges")

    db_sum = evidence_dir / "db_schema_summary.json"
    if not db_sum.exists():
        errors.append("Missing evidence/db_schema_summary.json")
    else:
        db = json.loads(db_sum.read_text(encoding="utf-8"))
        if int(db.get("total_tables", 0)) <= 0:
            errors.append("db_schema_summary.json has 0 tables")
        if int(db.get("total_foreign_keys", 0)) <= 0:
            errors.append("db_schema_summary.json has 0 foreign keys")

    for src in sorted(source_dir.glob("*.drawio")):
        try:
            ET.parse(src)
        except ET.ParseError as exc:
            errors.append(f"Invalid Draw.io XML in {src.name}: {exc}")

    for ext in ("*.drawio", "*.mmd", "*.d2", "*.puml"):
        for src in sorted(source_dir.glob(ext)):
            svg = out_svg / f"{src.stem}.svg"
            png = out_png / f"{src.stem}.png"
            if svg.exists() and svg.stat().st_size < MIN_ARTIFACT_BYTES:
                errors.append(f"Suspiciously small SVG (<{MIN_ARTIFACT_BYTES}B) for {src.name}")
            if not png.exists() or png.stat().st_size < MIN_ARTIFACT_BYTES:
                errors.append(f"Missing or suspiciously small PNG (<{MIN_ARTIFACT_BYTES}B) for {src.name}")

    for src in sorted(source_dir.glob("*.py")):
        png = out_png / f"{src.stem}.png"
        if not png.exists() or png.stat().st_size < MIN_ARTIFACT_BYTES:
            errors.append(f"Missing or suspiciously small PNG (<{MIN_ARTIFACT_BYTES}B) for {src.name}")

    st_exports = source_dir / "structurizr_exports"
    if not st_exports.exists() or len(list(st_exports.glob("*.puml"))) < 4:
        warnings.append("Fewer than 4 Structurizr C4 PlantUML exports found")

    return errors, warnings


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--arch-dir", type=Path, default=REPO_ROOT / "docs" / "architecture")
    args = parser.parse_args()

    errors, warnings = validate(args.arch_dir.resolve())
    print("=== ARCHITECTURE VALIDATION ===")
    for w in warnings:
        print(f"  [WARN] {w}")
    for e in errors:
        print(f"  [FAIL] {e}")
    if not errors and not warnings:
        print("  [PASS] All architecture model, evidence, XML, schema, TS dep, and artifact checks passed.")
    elif not errors:
        print(f"  [PASS WITH WARNINGS] 0 errors, {len(warnings)} warnings")
    else:
        print(f"  [FAIL] {len(errors)} errors, {len(warnings)} warnings")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
