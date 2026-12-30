"""Build/check the P00 capability register without executing application code.

The original supplied CSV is read-only. Static imports/references are evidence
of source linkage, never proof of runtime execution or semantic integration.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import io
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs/p00"
PORTFOLIO = ROOT / "TIMETABLE_COMPLETE_IMPLEMENTATION_PORTFOLIO_2026-11-16.csv"
PHASE_MAPPING = OUTPUT / "capability_phase_mapping_v1.json"
PREFIX = "TIMETABLE_P00"
REGISTER = OUTPUT / f"{PREFIX}_CAPABILITY_REGISTER_v1_2026-11-16.csv"
CORRECTED = OUTPUT / f"{PREFIX}_CORRECTED_PORTFOLIO_v1_2026-11-16.csv"
EVIDENCE = OUTPUT / "source_reference_evidence_v1.json"
FREEZE = OUTPUT / "baseline_manifest_v1.json"

# Supplement shorthand filenames and purely descriptive source_basis entries.
HINTS = {
  2: ["csat_solver.py"], 3: ["csat_solver.py"],
  13: ["timetable.py", "timetable_entry_faculty.py"],
  21: ["prm_mcts_scheduler.py"], 28: ["interval_tree.py"],
  33: ["pareto_optimizer.py"], 34: ["colmad_debate_engine.py"],
  41: ["database.py", "institution.py", "timetable.py"],
  42: ["fast_bulk_ingester.py"],
  45: ["ScheduleSetupWizard.tsx", "TimetableGrid.tsx"],
  46: ["institution_config.py", "institutional_slot_lock.py"],
  49: ["constraints.py", "multi_faculty_assignment.py", "faculty.py"],
  50: ["section.py"], 51: ["room.py", "course_typologies.py"],
  52: ["combined_cohort.py", "combined_cohorts.py"],
  53: ["time_slot.py", "institutional_slot_lock.py"],
  54: ["excel_parser.py", "import_excel.py"],
  55: ["section_subject.py", "wizard_defaults_service.py"],
  56: ["wizard_defaults_service.py", "constraints.py"],
  57: ["timetable.py", "conflict_checker.py", "excel_exporter.py", "csat_solver.py"],
  58: ["conflict_checker.py"], 59: ["constraints.py"],
  60: ["write_tools.py", "wizard_solve.py"], 61: ["wizard_solve.py"],
  63: ["wizard_solve.py"], 64: ["csat_solver.py"],
  66: ["laya_cpsat_integrator.py", "wizard_solve.py"],
  67: ["write_tools.py", "timetable.py", "timetable_entry_faculty.py"],
  68: ["database.py", "tenant_context.py", "institution.py"],
  69: ["auth.py", "auth_middleware.py", "security.py"],
  70: ["timetable.py", "write_tools.py"],
  71: ["concurrent_write_engine.py"],
  72: ["solve_service.py", "solver_run.py", "solver_tasks.py"],
  74: ["useSolver.ts"], 75: ["fast_bulk_ingester.py"],
  76: ["docker-compose.yml", "docker-compose.prod.yml", "auth.py"],
  77: ["alembic.ini", "env.py"], 78: ["Dockerfile", "docker-compose.yml"],
  79: ["wizard_solve.py", "solver_tasks.py"],
  80: ["ScheduleSetupWizard.tsx", "TimetableGrid.tsx", "timetable.py"],
  81: ["useSolver.ts", "ScheduleSetupWizard.tsx"],
  82: ["TimetableGrid.tsx", "institution_config.py", "time_slot.py"],
  84: ["configure.py", "institution.py", "institutional_configure.py"],
  85: ["excel_parser.py", "excel_exporter.py", "export.py", "import_excel.py"],
  86: ["calendar.py", "calendar_sync_service.py", "calendar_sync_engine.py"],
  87: ["exam_planner.py", "exam_inputs.py", "exam_tasks.py", "scenario.py"],
  90: ["gemini_service.py", "gemini_system2_service.py"],
  91: ["agent.py", "tool_registry.py", "mcp_server.py"],
  92: ["a2a_protocol_engine.py", "tool_registry.py"],
  94: ["campus_digital_twin_service.py", "telemetry.py"],
  96: ["course_typologies.py", "constraints.py"],
  97: ["incremental_validator.py", "write_tools.py", "TimetableGrid.tsx"],
  98: ["agent.py", "write_tools.py", "constraint_context_service.py"],
  99: ["conftest.py", "test_pytest_environment_router.py"],
 100: ["pytest_environment_router.py", "timetable_pytest_runner.py", "timetable_test_environments.py"],
 101: ["test_wizard_persistence_with_policy_stub.py", "test_wizard_policy_boundary.py"],
 102: ["playwright.config.ts", "package.json"],
 103: ["timetable_pytest_runner.py"],
 104: ["run_phase_b_full_solve.py", "run_phase_b_live_solve.py"],
 105: ["institution.py", "configure.py", "institutional_configure.py"],
}
GROUPS = {38: "durable-solve-jobs", 72: "durable-solve-jobs",
          40: "solve-progress", 74: "solve-progress",
          42: "bulk-persistence", 75: "bulk-persistence",
          43: "timetable-cache", 73: "timetable-cache"}
NOTES = {
  25: "No production Beam Search implementation established; keep deferred.",
  26: "No full-week cross-stage LNS coordinator established; local repair is not equivalent.",
  38: "The current wizard path dispatches durable Celery solve jobs with idempotency; direct SolveService execution remains a separate inline path. See P06/P07 synthetic HTTP and worker evidence; production reliability is not inferred.",
  63: "Diagnostic variable/reference does not establish retained full rejected-candidate evidence.",
  65: "Proposed scarcity-first coordination; source presence elsewhere is not implementation proof.",
  79: "The earlier fixed version-6 completion claim is stale; current source already derives version_id. P01 owns remaining fault injection.",
  94: "Telemetry/heuristic source does not establish genuine live calibrated sensor ingestion.",
  99: "Router and both scripts are required checkout assets; verify tracked paths and exact coverage.",
 100: "Disposable resources are required for database/service test lanes; production is read-only.",
 101: "Policy-stub persistence evidence is explicitly synthetic; do not call it real institutional approval.",
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def command(*args):
    result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return {"command": list(args), "exit_code": result.returncode,
            "stdout": result.stdout.strip(), "stderr": result.stderr.strip()}


def read_portfolio():
    with PORTFOLIO.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames
        data = list(reader)
    corrections = []
    for row in data:
        if None in row:
            if row["id"] != "CAP-062" or row[None] != ["Engineering"]:
                raise ValueError(f"Unexpected malformed portfolio row: {row['id']}")
            original = dict(row)
            row["evidence_needed"] += "," + row["owner"]
            row["owner"] = row.pop(None)[0]
            corrections.append({"id": row["id"], "original_parsed_fields": original,
                                "corrected_evidence_needed": row["evidence_needed"], "corrected_owner": row["owner"]})
    expected = {f"CAP-{i:03}" for i in range(1, 106)}
    if len(data) != 105 or {r["id"] for r in data} != expected:
        raise ValueError("Portfolio must contain exactly CAP-001..105, once each")
    return fields, data, corrections


def inventory():
    ignored = {".git", ".next", "node_modules", "__pycache__", ".venv", "venv", ".pytest_cache"}
    paths = set()
    for base in ("backend", "frontend/src", "scripts"):
        for path in (ROOT / base).rglob("*"):
            if path.is_file() and path.suffix in {".py", ".ts", ".tsx", ".ini"} and not any(p in ignored for p in path.parts):
                paths.add(path)
    for pattern in ("docker-compose*.yml", "conftest.py", "frontend/package.json", "frontend/*playwright*.ts", "backend/Dockerfile", "frontend/Dockerfile"):
        paths.update(p for p in ROOT.glob(pattern) if p.is_file())
    return sorted(paths)


def read_phase_mapping(rows):
    phase_rows = json.loads(PHASE_MAPPING.read_text(encoding="utf-8"))["capabilities"]
    mapping = {row["id"]: row for row in phase_rows}
    if len(phase_rows) != 105 or set(mapping) != {row["id"] for row in rows}:
        raise ValueError("Phase mapping must contain exactly the 105 unique capability IDs")
    phases = {f"P{number:02}" for number in range(20)}
    for row in phase_rows:
        if row["primary_phase"] not in phases or any(value not in phases for value in row["supporting_phases"]):
            raise ValueError(f"Unknown phase in mapping: {row['id']}")
    return mapping


def source_data(paths):
    data = {}
    for path in paths:
        rel = path.relative_to(ROOT).as_posix()
        content = path.read_text(encoding="utf-8-sig", errors="replace")
        definitions, imports, syntax_error = [], [], None
        if path.suffix == ".py":
            try:
                tree = ast.parse(content, filename=rel)
            except SyntaxError as error:
                syntax_error = f"{error.msg} at line {error.lineno}"
                tree = ast.Module(body=[], type_ignores=[])
            for node in ast.walk(tree):
                if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    definitions.append({"symbol": node.name, "line": node.lineno})
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imports.append((node.module, node.lineno))
                elif isinstance(node, ast.Import):
                    imports.extend((alias.name, node.lineno) for alias in node.names)
        data[rel] = {"sha256": sha(path), "definitions": definitions, "imports": imports, "text": content, "syntax_error": syntax_error}
    return data


def write_csv(path, fields, data):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(data)
    path.write_text(output.getvalue(), encoding="utf-8")


def verify_input_manifest():
    path = ROOT / "TIMETABLE_LATEST_20_FILES_EVIDENCE_MANIFEST_2026-11-16.csv"
    result = {"manifest_path": str(path), "available": path.is_file(), "entries": []}
    if not path.is_file():
        return result
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            options = [ROOT / row["filename"], ROOT / "docs" / row["filename"], ROOT / "docs/decisions" / row["filename"]]
            found = [candidate for candidate in options if candidate.is_file()]
            actual = found[0] if len(found) == 1 else None
            result["entries"].append({"filename": row["filename"], "resolved_path": str(actual) if actual else None,
                "expected_sha256": row["sha256"], "actual_sha256": sha(actual) if actual else None,
                "expected_bytes": int(row["bytes"]), "actual_bytes": actual.stat().st_size if actual else None,
                "matches": bool(actual and sha(actual) == row["sha256"] and actual.stat().st_size == int(row["bytes"]))})
    result["all_match"] = len(result["entries"]) == 20 and all(row["matches"] for row in result["entries"])
    return result


def build():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "input_manifest_verification_v1.json").write_text(json.dumps(verify_input_manifest(), indent=2) + "\n", encoding="utf-8")
    original_hash = sha(PORTFOLIO)
    fields, rows, corrections = read_portfolio()
    mapping = read_phase_mapping(rows)
    files = source_data(inventory())
    by_name = {}
    for relative in files:
        by_name.setdefault(Path(relative).name, []).append(relative)
    source_evidence, register = {}, []
    for row in rows:
        number = int(row["id"].split("-")[1])
        names = set(re.findall(r"[\w-]+\.(?:py|tsx|ts|yml)", row["implementation_or_tool"])) | set(HINTS.get(number, []))
        located = sorted({p for name in names for p in by_name.get(name, [])})
        references = []
        for target in located:
            if not target.endswith(".py"):
                continue
            stem = Path(target).stem
            # Exact imported module basename. This records an import edge, not
            # resolution of every alias or an assertion that a method executes.
            for caller, meta in files.items():
                if caller == target:
                    continue
                for module, line in meta["imports"]:
                    if module.rsplit(".", 1)[-1] == stem:
                        references.append({"source_target": target, "reference": f"{caller}:{line}",
                                           "kind": "AST_IMPORT_EDGE_NOT_EXECUTION"})
        production_refs = [r for r in references if "/tests/" not in r["reference"]]
        test_refs = [r for r in references if "/tests/" in r["reference"]]
        trace = {"located_source_files": [{"path": p, "sha256": files[p]["sha256"], "syntax_error_at_snapshot": files[p]["syntax_error"],
                                            "definitions": files[p]["definitions"]} for p in located],
                 "static_import_references": references,
                 "runtime_evidence": "NOT_EXECUTED_BY_P00",
                 "reference_limit": "Basename import linkage can be ambiguous for repeated module names. Inspect the real call chain before changing or certifying behavior.",
                 "note": NOTES.get(number, "Static source/reference inventory only; reported status remains a historical claim until the owning phase supplies runtime evidence.")}
        source_evidence[row["id"]] = trace
        phase = mapping[row["id"]]["primary_phase"]
        register.append({**row, "primary_phase": phase,
                         "supporting_phases": ";".join(mapping[row["id"]]["supporting_phases"]),
                         "implementation_owner": f"{phase} engineering owner",
                         "component_owner_group": GROUPS.get(number, row["id"]),
                         "disposition": mapping[row["id"]]["disposition"],
                         "current_evidence_level": "SOURCE_AND_STATIC_IMPORT_EDGES" if production_refs else "SOURCE_LOCATED" if located else "NO_SOURCE_LINK_ESTABLISHED",
                         "source_definition_files": ";".join(located),
                         "static_production_references": ";".join(r["reference"] for r in production_refs),
                         "static_test_references": ";".join(r["reference"] for r in test_refs),
                         "runtime_evidence": "NOT_EXECUTED_BY_P00",
                         "acceptance_artifact_required": f"verification_artifacts/{phase.lower()}_<date>/ evidence required; not yet a certificate",
                         "evidence_detail": "docs/p00/source_reference_evidence_v1.json#" + row["id"],
                         "current_review_note": trace["note"]})
    write_csv(CORRECTED, fields, rows)
    write_csv(REGISTER, list(register[0]), register)
    EVIDENCE.write_text(json.dumps({"source_portfolio_sha256": original_hash,
                                   "corrections": corrections, "capabilities": source_evidence}, indent=2) + "\n", encoding="utf-8")
    current_snapshot = {"captured_at_utc": datetime.now(timezone.utc).isoformat(),
                        "scope": "Latest static-source snapshot; concurrent phase edits may be present. This is not runtime execution proof.",
                        "head": command("git", "rev-parse", "HEAD")["stdout"],
                        "working_status": command("git", "status", "--porcelain=v1"),
                        "source_file_hashes": {p: meta["sha256"] for p, meta in files.items()},
                        "python_syntax_errors": {p: meta["syntax_error"] for p, meta in files.items() if meta["syntax_error"]},
                        "phase_mapping_sha256": sha(PHASE_MAPPING),
                        "original_portfolio_sha256": original_hash,
                        "laya_container_identity": command("docker", "inspect", "vfstr_laya_gpu", "--format", "{{.State.Status}}|{{.Image}}|{{.Config.Image}}")}
    (OUTPUT / "source_snapshot_latest.json").write_text(json.dumps(current_snapshot, indent=2) + "\n", encoding="utf-8")
    if not FREEZE.exists():
        runtime = {name: command("docker", "inspect", name, "--format", "{{json .State}}|{{.Image}}|{{.Config.Image}}")
                   for name in ("vfstr_postgres", "vfstr_redis", "vfstr_backend", "vfstr_celery_worker", "vfstr_frontend", "vfstr_laya_gpu")}
        packages = {}
        for package in ("pytest", "SQLAlchemy", "fastapi", "ortools", "celery", "torch"):
            try:
                packages[package] = importlib.metadata.version(package)
            except importlib.metadata.PackageNotFoundError:
                packages[package] = "not installed in this host interpreter"
        tracked = command("git", "ls-files", "-z")["stdout"].split("\x00")
        tracked_hashes = {p: sha(ROOT / p) for p in tracked if p and (ROOT / p).is_file()}
        required = ["conftest.py", "backend/conftest.py", "backend/tests/pytest_environment_router.py",
                    "scripts/timetable_pytest_runner.py", "scripts/timetable_test_environments.py"]
        prior_summary = ROOT / "verification_artifacts/automatic_pytest_environments_20261116/summary.json"
        freeze = {"frozen_at_utc": datetime.now(timezone.utc).isoformat(),
                  "head": command("git", "rev-parse", "HEAD")["stdout"],
                  "scope": "Concurrent P00/P01/P02 worktree snapshot, not an immutable HEAD-only runtime certification. Baseline is written once; later checks do not overwrite it.",
                  "working_status_at_freeze": command("git", "status", "--porcelain=v1"),
                  "host_python": {"executable": sys.executable, "version": sys.version, "packages": packages},
                  "docker_ps_all": command("docker", "ps", "-a", "--format", "{{.Names}}|{{.Image}}|{{.Status}}"),
                  "docker_selected_identity": runtime,
                  "tracked_worktree_file_hashes": tracked_hashes,
                  "source_portfolio_sha256": original_hash,
                  "phase_mapping_sha256": sha(PHASE_MAPPING),
                  "required_test_assets": [{"path": p, "tracked": p in tracked_hashes,
                                             "exists": (ROOT / p).is_file(), "sha256": sha(ROOT / p) if (ROOT / p).is_file() else None} for p in required],
                  "prior_test_summary": json.loads(prior_summary.read_text(encoding="utf-8")) if prior_summary.is_file() else None,
                  "prior_test_summary_availability": "saved local artifact" if prior_summary.is_file() else "not present in this checkout; no historical result inferred",
                  "prior_test_result_not_rerun": True}
        FREEZE.write_text(json.dumps(freeze, indent=2) + "\n", encoding="utf-8")
    if sha(PORTFOLIO) != original_hash:
        raise AssertionError("Original supplied portfolio was changed")
    return check()


def check():
    fields, original, _ = read_portfolio()
    with CORRECTED.open(encoding="utf-8", newline="") as handle:
        corrected = list(csv.DictReader(handle))
    with REGISTER.open(encoding="utf-8", newline="") as handle:
        register = list(csv.DictReader(handle))
    expected = {f"CAP-{i:03}" for i in range(1, 106)}
    mapping = read_phase_mapping(original)
    assert corrected == original, "Versioned corrected copy changed source meanings"
    assert len(register) == 105 and {r["id"] for r in register} == expected
    assert all(None not in r for r in register + corrected), "Malformed CSV output"
    assert all(re.fullmatch(r"P\d\d", r["primary_phase"]) and r["implementation_owner"] and r["acceptance_artifact_required"] for r in register)
    assert all(row["primary_phase"] == mapping[row["id"]]["primary_phase"] for row in register), "Register phase differs from versioned mapping"
    assert all((ROOT / path).is_file() for r in register for path in r["source_definition_files"].split(";") if path)
    details = json.loads(EVIDENCE.read_text(encoding="utf-8"))
    baseline = json.loads(FREEZE.read_text(encoding="utf-8"))
    assert details["source_portfolio_sha256"] == baseline["source_portfolio_sha256"] == sha(PORTFOLIO)
    assert set(details["capabilities"]) == expected
    assert all(asset["exists"] and asset["tracked"] for asset in baseline["required_test_assets"])
    result = {"capabilities": 105, "duplicate_ids": 0, "missing_ids": 0,
              "corrected_rows": len(details["corrections"]), "original_preserved": True,
              "evidence_levels": dict(Counter(r["current_evidence_level"] for r in register)),
              "tracked_runner_assets": len(baseline["required_test_assets"]),
              "scope": "P00 structural/source-reference checks; no new feature execution certificate"}
    (OUTPUT / "register_check_v1.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check existing artifacts without rebuilding source references")
    args = parser.parse_args()
    print(json.dumps(check() if args.check else build(), indent=2))
