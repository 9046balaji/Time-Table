#!/usr/bin/env python3
"""Comprehensive source-to-documentation drift detector (stdlib-only).

Checks beyond simple file counts:
  1. Live filesystem counts match docs/architecture/model/architecture.json.
  2. docs/architecture/README.md reflects current architecture.json counts.
  3. All relative Markdown links resolve across README.md, PRODUCT.md,
     RELEASE_CHECKLIST.md, docs/architecture/README.md, and docs/site/docs/*.md.
  4. README.md and PRODUCT.md version citations match backend/requirements.txt
     and frontend/package.json.
  5. db_schema_summary.json and frontend_lib_dependencies.json are valid,
     populated, and preserve 0 circular TS dependencies.
  6. Protected service parity (vfstr_laya_gpu and vfstr_laya_cpu) in AGENTS.md
     and RELEASE_CHECKLIST.md.
  7. Tracked tooling configs and lockfiles exist under config/docs/.
  8. No unintended removed-tool artifacts (.openwiki.json, openwiki-update.yml).
  9. No obvious secret/private-key patterns leaked into tracked docs.

Usage:
  python scripts/verify_docs.py
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

SECRET_PATTERNS = [
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
]

PERSONAL_PATH_PATTERNS = [
    re.compile(r"[A-Za-z]:\\Users\\(?!<)[^\\\s\"'`]+", re.IGNORECASE),
    re.compile(r"/Users/(?!<)[^/\s\"'`]+"),
    re.compile(r"C:\\ProgramData\\anaconda3\\", re.IGNORECASE),
]


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _extract_req_version(req_path: Path, pkg: str) -> str | None:
    pattern = re.compile(rf"^{re.escape(pkg)}(?:\[[^\]]+\])?==([^\s;#]+)", re.MULTILINE)
    m = pattern.search(_read_text(req_path))
    return m.group(1) if m else None


def _check_relative_links(md_path: Path, errors: list[str]) -> int:
    text = _read_text(md_path)
    checked = 0
    for m in re.finditer(r"\[[^\]]+\]\(([^)#\s]+)", text):
        target = m.group(1)
        if target.startswith(("http://", "https://", "mailto:", "#", "file://")):
            continue
        checked += 1
        resolved = (md_path.parent / target).resolve()
        if not resolved.exists():
            rel = md_path.relative_to(REPO_ROOT).as_posix()
            errors.append(f"{rel}: broken relative link -> {target}")
    return checked


def _count_tracked_workflows(wf_dir: Path) -> int:
    """Count Git-tracked workflows when in a Git repo, else fall back to disk (for test fixtures)."""
    if not wf_dir.exists():
        return 0
    if (REPO_ROOT / ".git").exists():
        try:
            out = subprocess.check_output(
                ["git", "ls-files", "--", ".github/workflows/*.yml"],
                cwd=REPO_ROOT,
                text=True,
                stderr=subprocess.DEVNULL,
            )
            tracked = [line for line in out.splitlines() if line.strip() and (REPO_ROOT / line).exists()]
            if tracked:
                return len(tracked)
        except Exception:
            pass
    return sum(1 for _ in wf_dir.glob("*.yml"))


def main() -> int:
    """Check source, site navigation and contract consistency."""
    errors: list[str] = []

    arch_path = REPO_ROOT / "docs" / "architecture" / "model" / "architecture.json"
    if not arch_path.exists():
        print("[FAIL] Missing docs/architecture/model/architecture.json")
        return 1
    arch = json.loads(_read_text(arch_path))
    summary = arch.get("summary", {})

    if (REPO_ROOT / ".git").exists():
        import hashlib

        record = json.loads(_read_text(REPO_ROOT / "docs/architecture/evidence/reference-inputs.json"))
        owners = subprocess.check_output(["git", "ls-files", *record["patterns"]],
                                         cwd=REPO_ROOT, text=True).splitlines()
        if set(owners) != {name for name in record["files"] if not name.startswith("docs/")}:
            errors.append("Reference inputs changed. Run scripts/build_doc_references.py")
        for name, digest in record["files"].items():
            file = REPO_ROOT / name
            if not file.is_file() or hashlib.sha256(file.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != digest:
                errors.append(f"Reference drift at {name}. Run scripts/build_doc_references.py")

    # 1. Live filesystem counts vs architecture.json
    app_dir = REPO_ROOT / "frontend" / "src" / "app"
    live_counts = {
        "frontend_routes": sum(
            1
            for p in app_dir.rglob("page.tsx")
            if not any(part.startswith("_") for part in p.parent.relative_to(app_dir).parts)
        ),
        "api_v1_routers": sum(
            1
            for p in (REPO_ROOT / "backend" / "app" / "api" / "v1").glob("*.py")
            if p.name not in {"__init__.py", "router.py"}
        ),
        "core_modules": sum(
            1 for p in (REPO_ROOT / "backend" / "app" / "core").glob("*.py") if p.name != "__init__.py"
        ),
        "db_model_modules": sum(
            1 for p in (REPO_ROOT / "backend" / "app" / "models").glob("*.py") if p.name != "__init__.py"
        ),
        "alembic_migrations": sum(1 for _ in (REPO_ROOT / "backend" / "alembic" / "versions").glob("*.py")),
        "service_modules": sum(
            1 for p in (REPO_ROOT / "backend" / "app" / "services").glob("*.py") if p.name != "__init__.py"
        ),
        "solver_modules": sum(
            1 for p in (REPO_ROOT / "backend" / "solver").glob("*.py") if p.name != "__init__.py"
        ),
        "task_modules": sum(
            1 for p in (REPO_ROOT / "backend" / "tasks").glob("*.py") if p.name != "__init__.py"
        ),
        "parser_modules": sum(
            1 for p in (REPO_ROOT / "backend" / "parser").glob("*.py") if p.name != "__init__.py"
        ),
        "workflows": _count_tracked_workflows(REPO_ROOT / ".github" / "workflows"),
    }
    for key, actual in live_counts.items():
        recorded = summary.get(key)
        if recorded != actual:
            errors.append(
                f"architecture.json drift: {key} recorded={recorded}, actual={actual} (re-run scripts/extract_architecture.py)"
            )

    # 2. docs/architecture/README.md count parity
    arch_readme = REPO_ROOT / "docs" / "architecture" / "README.md"
    if arch_readme.exists():
        text = _read_text(arch_readme)
        for label, key in [
            ("Frontend App Router pages", "frontend_routes"),
            ("Backend API v1 router modules", "api_v1_routers"),
            ("Core modules", "core_modules"),
            ("SQLAlchemy model modules", "db_model_modules"),
            ("Alembic migrations", "alembic_migrations"),
            ("Service modules", "service_modules"),
            ("Solver modules", "solver_modules"),
            ("GitHub Actions workflows", "workflows"),
        ]:
            val = summary.get(key)
            if val is not None and not re.search(rf"\|\s*{re.escape(label)}[^|]*\|\s*{val}\b", text):
                errors.append(f"docs/architecture/README.md drift: '{label}' expected count {val}")
    else:
        errors.append("Missing docs/architecture/README.md")

    # 3. Relative links across authoritative docs (optional gitignored docs checked when present)
    md_files = [
        REPO_ROOT / "README.md",
        REPO_ROOT / "RELEASE_CHECKLIST.md",
        REPO_ROOT / "docs" / "architecture" / "README.md",
    ]
    optional_product = REPO_ROOT / "PRODUCT.md"
    if optional_product.exists():
        md_files.insert(1, optional_product)
    site_docs_dir = REPO_ROOT / "docs" / "site" / "docs"
    if site_docs_dir.exists():
        md_files.extend(sorted(site_docs_dir.glob("*.md")))
        pages = {p.name for p in site_docs_dir.glob("*.md")}
        nav = re.findall(r'"([^"]+\.md)"', _read_text(REPO_ROOT / "docs/zensical.toml"))
        if sorted(pages) != sorted(nav):
            errors.append("Site navigation must list every Markdown topic once")
        contract = json.loads(_read_text(site_docs_dir / "generated/contract.json"))
        for method, path in re.findall(r"`(GET|POST|PUT|PATCH|DELETE) (/[^\s`]+)`", _read_text(site_docs_dir / "apis.md")):
            if method.lower() not in contract["paths"].get("/api/v1" + path, {}):
                errors.append(f"Undocumented API example {method} {path}")
        for page in pages:
            content = _read_text(site_docs_dir / page)
            if "repo://" in content or "node-docs/.bin" in content or ".doc-tools/site/" in content:
                errors.append(f"Obsolete reference in {page}")
        workflow_page = _read_text(site_docs_dir / "workflows.md")
        if len(re.findall(r"^## ", workflow_page, re.M)) != _count_tracked_workflows(REPO_ROOT / ".github/workflows"):
            errors.append("Regenerate workflow reference")

    links_checked = 0
    for md in md_files:
        if md.exists():
            links_checked += _check_relative_links(md, errors)
        else:
            errors.append(f"Missing authoritative doc: {md.relative_to(REPO_ROOT).as_posix()}")

    # 4. Manifest version parity in README.md (and PRODUCT.md when present locally)
    req_path = REPO_ROOT / "backend" / "requirements.txt"
    pkg_path = REPO_ROOT / "frontend" / "package.json"
    fastapi_ver = _extract_req_version(req_path, "fastapi")
    celery_ver = _extract_req_version(req_path, "celery")
    next_ver = json.loads(_read_text(pkg_path)).get("dependencies", {}).get("next")
    version_targets = [
        ("README.md", [("FastAPI", fastapi_ver), ("Celery", celery_ver), ("Next.js", next_ver)]),
    ]
    if optional_product.exists():
        version_targets.append(("PRODUCT.md", [("FastAPI", fastapi_ver), ("Next.js", next_ver)]))
    for doc_name, pairs in version_targets:
        dtext = _read_text(REPO_ROOT / doc_name)
        for label, ver in pairs:
            if ver and ver not in dtext:
                errors.append(f"{doc_name} version drift: {label} manifest={ver} missing")

    # 5. Evidence artifact structural invariants (no hardcoded table/FK count thresholds)
    db_sum_path = REPO_ROOT / "docs" / "architecture" / "evidence" / "db_schema_summary.json"
    if db_sum_path.exists():
        db_sum = json.loads(_read_text(db_sum_path))
        total_tables = db_sum.get("total_tables")
        tenant_tables = db_sum.get("tenant_scoped_tables")
        non_tenant = db_sum.get("non_tenant_tables")
        total_fks = db_sum.get("total_foreign_keys")
        tables_map = db_sum.get("tables")
        if not isinstance(total_tables, int) or total_tables <= 0:
            errors.append(f"db_schema_summary.json invalid total_tables: {total_tables!r}")
        if not isinstance(total_fks, int) or total_fks <= 0:
            errors.append(f"db_schema_summary.json invalid total_foreign_keys: {total_fks!r}")
        if (
            isinstance(total_tables, int)
            and isinstance(tenant_tables, int)
            and isinstance(non_tenant, list)
            and tenant_tables + len(non_tenant) != total_tables
        ):
            errors.append(
                f"db_schema_summary.json inconsistent table split: tenant={tenant_tables} + non_tenant={len(non_tenant)} != total={total_tables}"
            )
        if isinstance(tables_map, dict) and isinstance(total_tables, int) and len(tables_map) != total_tables:
            errors.append(
                f"db_schema_summary.json table map mismatch: len(tables)={len(tables_map)} != total_tables={total_tables}"
            )
    else:
        errors.append("Missing docs/architecture/evidence/db_schema_summary.json")

    fe_deps_path = REPO_ROOT / "docs" / "architecture" / "evidence" / "frontend_lib_dependencies.json"
    if fe_deps_path.exists():
        fe_deps = json.loads(_read_text(fe_deps_path))
        if fe_deps.get("circular_dependencies"):
            errors.append(f"Frontend src/lib circular dependencies detected: {fe_deps['circular_dependencies']}")
        if fe_deps.get("files_analyzed", len(fe_deps.get("nodes", []))) == 0 and not fe_deps.get("files"):
            errors.append("frontend_lib_dependencies.json has 0 analyzed files")
    else:
        errors.append("Missing docs/architecture/evidence/frontend_lib_dependencies.json")

    # 6. Protected service parity (AGENTS.md is gitignored; verify when present)
    for rel in ["AGENTS.md", "RELEASE_CHECKLIST.md"]:
        p = REPO_ROOT / rel
        if p.exists():
            txt = _read_text(p)
            for svc in ("vfstr_laya_gpu", "vfstr_laya_cpu"):
                if svc not in txt:
                    errors.append(f"{rel}: missing protected service reference '{svc}'")

    # 7. Tracked tooling configs and lockfiles
    for rel in [
        "docs/zensical.toml",
        "config/docs/cspell.json",
        "config/docs/.markdownlint-cli2.jsonc",
        "config/docs/spectral.yaml",
        "config/docs/requirements-docs.lock.txt",
        "config/docs/package.json",
        "config/docs/package-lock.json",
    ]:
        if not (REPO_ROOT / rel).exists():
            errors.append(f"Missing tracked docs config/lockfile: {rel}")

    # 8. No unintended removed-tool artifacts
    for unwanted in [".openwiki.json", ".github/workflows/openwiki-update.yml"]:
        if (REPO_ROOT / unwanted).exists():
            errors.append(f"Unintended removed-tool artifact present: {unwanted}")

    # 9. Basic secret-pattern & personal hardcoded-path guard across authoritative docs
    for md in md_files:
        if not md.exists():
            continue
        txt = _read_text(md)
        for pat in SECRET_PATTERNS:
            if pat.search(txt):
                errors.append(f"{md.relative_to(REPO_ROOT).as_posix()}: matched secret pattern {pat.pattern}")
        for pat in PERSONAL_PATH_PATTERNS:
            if pat.search(txt):
                errors.append(f"{md.relative_to(REPO_ROOT).as_posix()}: hardcoded local path matched {pat.pattern}")

    if errors:
        print("=== DOCUMENTATION DRIFT DETECTED ===")
        for err in errors:
            print(f"  [FAIL] {err}")
        return 1

    print("=== DOCUMENTATION DRIFT CHECK ===")
    print(
        f"  [PASS] {len(live_counts)} architecture counts, {len(md_files)} docs, "
        f"{links_checked} relative links, manifest versions, evidence invariants, "
        "protected-service parity, tracked configs, and secret scan passed."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
