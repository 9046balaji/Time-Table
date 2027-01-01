#!/usr/bin/env python3
"""Negative & positive tests for scripts/verify_docs.py drift detection."""
from __future__ import annotations

import importlib.util
import json
import shutil
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "verify_docs.py"


def _load_verifier():
    spec = importlib.util.spec_from_file_location("verify_docs", SCRIPT_PATH)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def _copy_fixture(dst: Path) -> None:
    for rel in [
        "README.md",
        "RELEASE_CHECKLIST.md",
        "backend/requirements.txt",
        "frontend/package.json",
        "docs/zensical.toml",
        "docs/architecture/README.md",
        "docs/architecture/model/architecture.json",
        "docs/documentation-checklist.md",
        "docs/architecture/evidence/db_schema_summary.json",
        "docs/architecture/evidence/frontend_lib_dependencies.json",
        "docs/architecture/evidence/solver_benchmarks_sanitized.json",
        "docs/architecture/evidence/traceability.json",
        "config/docs/cspell.json",
        "config/docs/.markdownlint-cli2.jsonc",
        "config/docs/spectral.yaml",
        "config/docs/requirements-docs.lock.txt",
        "config/docs/package.json",
        "config/docs/package-lock.json",
    ]:
        src = REPO_ROOT / rel
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)
    shutil.copytree(REPO_ROOT / "docs" / "site" / "docs", dst / "docs" / "site" / "docs")
    # Create exact count of dummy files matching architecture.json
    arch = json.loads((REPO_ROOT / "docs" / "architecture" / "model" / "architecture.json").read_text(encoding="utf-8"))
    s = arch["summary"]
    for i in range(s["frontend_routes"]):
        p = dst / "frontend" / "src" / "app" / f"r{i}" / "page.tsx"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("", encoding="utf-8")
    for rel_dir, key, skip in [
        ("backend/app/api/v1", "api_v1_routers", None),
        ("backend/app/core", "core_modules", None),
        ("backend/app/models", "db_model_modules", None),
        ("backend/alembic/versions", "alembic_migrations", None),
        ("backend/app/services", "service_modules", None),
        ("backend/solver", "solver_modules", None),
        ("backend/tasks", "task_modules", None),
        ("backend/parser", "parser_modules", None),
    ]:
        d = dst / rel_dir
        d.mkdir(parents=True, exist_ok=True)
        for i in range(s[key]):
            (d / f"m{i}.py").write_text("", encoding="utf-8")
    wf = dst / ".github" / "workflows"
    wf.mkdir(parents=True, exist_ok=True)
    for i in range(s["workflows"]):
        (wf / f"w{i}.yml").write_text("", encoding="utf-8")
    # Minimal stub targets for README relative links so fixture is self-contained
    for stub in [
        "docs/p00/TIMETABLE_P00_CAPABILITY_REGISTER_v1_2026-11-16.csv",
        "docs/master_data_fix_status_2026-11-05.md",
        "docs/testing_environments.md",
        "docs/CODE_QUALITY_IMPLEMENTATION_PLAN.md",
        "docs/CODE_QUALITY_PROGRESS.md",
        "docs/CODE_QUALITY_AUDIT_REPORT.md",
        "docs/FINAL_DATABASE_MIGRATION_RUNBOOK.md",
        "docs/PRODUCTION_CONFIGURATION_CONTRACT.md",
        "docs/architecture/AUDIT_REPORT.md",
        "docs/architecture/decisions/0001-architecture-as-code.md",
        "docs/architecture/model/workspace.dsl",
        "docs/architecture/source/structurizr_exports",
        "docs/review1_evidence/screenshots/01_dashboard_overview.png",
        "docs/review1_evidence/screenshots/02_section_weekly_timetable.png",
        "docs/review1_evidence/screenshots/06_constraints_validation.png",
        "docs/review1_evidence/screenshots/08_analytics_observatory.png",
    ]:
        p = dst / stub
        if stub.endswith("structurizr_exports"):
            p.mkdir(parents=True, exist_ok=True)
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("", encoding="utf-8")
    for stub_dir in [
        "docs/architecture/source",
        "docs/architecture/generated/png",
        "docs/architecture/generated/svg",
    ]:
        (dst / stub_dir).mkdir(parents=True, exist_ok=True)
    # Touch referenced diagram files in docs/architecture/README.md
    for rel in [
        "docs/architecture/source/system_architecture.drawio",
        "docs/architecture/source/security_trust_boundaries.drawio",
        "docs/architecture/source/ai_ml_integration.drawio",
        "docs/architecture/source/solver_architecture.d2",
        "docs/architecture/source/celery_redis_tasks.mmd",
        "docs/architecture/source/cicd_pipeline.mmd",
        "docs/architecture/source/auth_rbac_sequence.puml",
        "docs/architecture/source/api_request_lifecycle.puml",
        "docs/architecture/source/deployment_architecture.py",
        "docs/architecture/source/database_erd_core.mmd",
        "docs/architecture/source/excel_import_pipeline.mmd",
        "docs/architecture/source/frontend_lib_dependencies.dot",
        "docs/architecture/generated/png/system_architecture.png",
        "docs/architecture/generated/png/security_trust_boundaries.png",
        "docs/architecture/generated/png/ai_ml_integration.png",
        "docs/architecture/generated/png/solver_architecture.png",
        "docs/architecture/generated/png/celery_redis_tasks.png",
        "docs/architecture/generated/png/cicd_pipeline.png",
        "docs/architecture/generated/png/auth_rbac_sequence.png",
        "docs/architecture/generated/png/api_request_lifecycle.png",
        "docs/architecture/generated/png/deployment_architecture.png",
        "docs/architecture/generated/png/database_erd_core.png",
        "docs/architecture/generated/png/excel_import_pipeline.png",
        "docs/architecture/generated/png/frontend_lib_dependencies.png",
        "docs/architecture/generated/svg/classes_backend_solver.svg",
    ]:
        (dst / rel).write_text("", encoding="utf-8")


def _run_case(mod, mutate_fn, expect_rc: int, label: str) -> bool:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        _copy_fixture(root)
        mutate_fn(root)
        mod.REPO_ROOT = root
        rc = mod.main()
        ok = rc == expect_rc
        print(f"  [{'PASS' if ok else 'FAIL'}] {label} (rc={rc}, expected={expect_rc})")
        return ok


def main() -> int:
    mod = _load_verifier()
    cases = [
        (
            "missing_navigation",
            lambda r: (r / "docs/zensical.toml").write_text('nav = []', encoding="utf-8"),
            1,
        ),
        (
            "wrong_method",
            lambda r: (r / "docs/site/docs/apis.md").write_text("`DELETE /auth/login`", encoding="utf-8"),
            1,
        ),
        (
            "workflow_reference_missing",
            lambda r: (r / "docs/site/docs/workflows.md").write_text("# Workflows", encoding="utf-8"),
            1,
        ),

        ("baseline_valid", lambda r: None, 0),
        (
            "stale_architecture_count",
            lambda r: (r / "backend" / "solver" / "extra_drift.py").write_text("", encoding="utf-8"),
            1,
        ),
        (
            "broken_relative_link",
            lambda r: (r / "docs" / "site" / "docs" / "index.md").write_text(
                "[Broken](does-not-exist.md)\n", encoding="utf-8"
            ),
            1,
        ),
        (
            "stale_product_version",
            lambda r: (r / "PRODUCT.md").write_text("Uses Next.js 14 and FastAPI 0.115.\n", encoding="utf-8"),
            1,
        ),
        (
            "circular_frontend_deps",
            lambda r: (r / "docs" / "architecture" / "evidence" / "frontend_lib_dependencies.json").write_text(
                json.dumps({"files_analyzed": 2, "circular_dependencies": [["a.ts", "b.ts"]]}),
                encoding="utf-8",
            ),
            1,
        ),
        (
            "missing_protected_service",
            lambda r: (r / "RELEASE_CHECKLIST.md").write_text("# Checklist\nNo protected ref.\n", encoding="utf-8"),
            1,
        ),
        (
            "leftover_openwiki_artifact",
            lambda r: (r / ".openwiki.json").write_text("{}", encoding="utf-8"),
            1,
        ),
        (
            "secret_pattern_leak",
            lambda r: (r / "docs" / "site" / "docs" / "security.md").write_text(
                "Leak: " + "-----BEGIN " + "RSA PRIVATE KEY-----\n", encoding="utf-8"
            ),
            1,
        ),
        (
            "hardcoded_local_path",
            lambda r: (r / "docs" / "site" / "docs" / "developer-guide.md").write_text(
                "Run C:\\Users\\alice\\env\\python.exe\n", encoding="utf-8"
            ),
            1,
        ),
    ]
    print("=== VERIFY_DOCS NEGATIVE & POSITIVE TESTS ===")
    passed = sum(1 for label, fn, rc in cases if _run_case(mod, fn, rc, label))

    # Git-aware reference-inputs.json manifest tests (exercises the `.git` branch)
    import hashlib
    import io
    import subprocess
    from contextlib import redirect_stdout

    def _run_git_case(label: str, mutate_fn, expect_rc: int, expect_substr: str) -> bool:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _copy_fixture(root)
            tracked_src = root / "backend" / "solver" / "m0.py"
            tracked_src.write_text("# solver stub\n", encoding="utf-8")
            manifest_path = root / "docs" / "architecture" / "evidence" / "reference-inputs.json"
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            artifacts = [
                "docs/site/docs/dictionary.md",
                "docs/site/docs/configuration.md",
                "docs/site/docs/workflows.md",
                "docs/site/docs/generated/contract.json",
            ]
            files = {
                name: hashlib.sha256((root / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                for name in ["backend/solver/m0.py", *artifacts]
            }
            manifest_path.write_text(
                json.dumps({"patterns": ["backend/solver/m0.py"], "files": files}, indent=2),
                encoding="utf-8",
            )
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "add", "backend/solver/m0.py"], cwd=root, check=True)
            mutate_fn(root, tracked_src, manifest_path)
            mod.REPO_ROOT = root
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = mod.main()
            out = buf.getvalue()
            ok = (rc == expect_rc) and (expect_substr in out)
            print(f"  [{'PASS' if ok else 'FAIL'}] {label} (rc={rc}, expected={expect_rc})")
            return ok

    git_cases = [
        ("git_manifest_valid", lambda r, s, m: None, 0, "[PASS]"),
        (
            "git_manifest_source_modified",
            lambda r, s, m: s.write_text("# drifted\n", encoding="utf-8"),
            1,
            "Reference drift at backend/solver/m0.py",
        ),
        (
            "git_manifest_artifact_modified",
            lambda r, s, m: (r / "docs/site/docs/dictionary.md").write_text("# edited\n", encoding="utf-8"),
            1,
            "Reference drift at docs/site/docs/dictionary.md",
        ),
        (
            "git_manifest_source_deleted",
            lambda r, s, m: s.unlink(),
            1,
            "Reference drift at backend/solver/m0.py",
        ),
    ]
    git_passed = sum(1 for args in git_cases if _run_git_case(*args))
    total = len(cases) + len(git_cases)
    total_passed = passed + git_passed
    print(f"Total: {total} | Passed: {total_passed} | Failed: {total - total_passed}")
    return 0 if total_passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
