#!/usr/bin/env python3
"""Incremental, local-only repository index for Codex project memory."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import posixpath
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parents[3]
MEMORY = ROOT / ".agents" / "memory"
DB = MEMORY / "state" / "project-memory.sqlite3"
CODEMAP = MEMORY / "CODEMAP.md"
SOURCES = MEMORY / "SOURCES.json"
CONFIG_MAP = MEMORY / "CONFIG.md"
KNOWLEDGE_SOURCES: dict[str, list[str]] = {
    "knowledge/architecture.md": ["backend/main.py", "backend/app/api/v1/router.py", "backend/app/core/database.py", "backend/app/core/tenant_context.py", "backend/requirements.txt", "frontend/package.json"],
    "knowledge/generation.md": ["backend/app/api/v1/wizard_solve.py", "backend/app/api/v1/solve_jobs.py", "backend/tasks/solve_job_tasks.py", "backend/app/services/solver_calendar_inputs.py", "backend/app/services/academic_policy_compiler.py", "backend/app/services/academic_policy_solver_bridge.py", "backend/solver/csat_solver.py", "backend/solver/dynamic_constraint_compiler.py", "backend/solver/conflict_checker.py", "backend/solver/acceptance_metrics.py", "backend/app/services/canonical_session_schedule_validator.py", "backend/app/api/v1/solve.py", "backend/app/services/solve_service.py", "backend/app/services/agent_workflow_graph.py", "backend/app/services/agent_workflow_store.py", "backend/app/observability/capability_register.py", "backend/app/observability/__init__.py", "backend/solver/adaptive_lns_rl.py"],
    "knowledge/workflows.md": ["AGENTS.md", "Makefile", "frontend/package.json", "backend/requirements.txt", "backend/app/services/analytics_service.py", "backend/tests/test_analytics_truthfulness.py", "backend/app/services/institutional_configure_service.py", "backend/tests/test_master_data_phase2.py", "backend/app/services/timetable_service.py", "frontend/src/design-system/tokens.css", "frontend/src/components/rooms/VenueDetailModal.tsx", "frontend/src/components/rooms/__tests__/VenueDetailModal.test.tsx", "frontend/src/components/rooms/VenueMasterProfile.tsx", "frontend/src/components/rooms/VenueEditModal.tsx", "frontend/src/components/sections/InstitutionalConfigurationManager.tsx", "frontend/src/components/sections/__tests__/InstitutionalConfigurationManager.test.tsx", "frontend/src/components/sections/SectionDetailModal.tsx", "frontend/src/components/sections/SectionEditModal.tsx", "frontend/src/components/sections/SectionMasterProfile.tsx", "frontend/src/components/subjects/CurriculumDetailModal.tsx", "frontend/src/components/subjects/CurriculumEditModal.tsx", "frontend/src/components/faculty/FacultyDetailModal.tsx", "frontend/src/components/faculty/FacultyMasterProfile.tsx", "frontend/src/components/faculty/FacultyEditModal.tsx", "frontend/src/components/sections/AssignmentEditor.tsx", "frontend/src/components/sections/__tests__/AssignmentEditor.test.tsx", "frontend/src/components/sections/YearShiftCalendarEditor.tsx", "frontend/src/components/sections/__tests__/YearShiftCalendarEditor.test.tsx", "frontend/src/components/faculty/__tests__/FacultyMasterProfile.test.tsx", "backend/app/schemas/room.py", "frontend/src/components/sections/SectionSubjectAssignmentManager.tsx", "frontend/src/components/sections/curriculum-assignments.css", "frontend/src/components/sections/__tests__/SectionSubjectAssignmentManager.test.tsx", "frontend/src/components/sections/BulkMasterStateEditor.tsx", "frontend/src/components/sections/__tests__/BulkMasterDataTools.test.tsx", "frontend/src/components/rooms/__tests__/VenueEditModal.test.tsx", "frontend/src/components/faculty/__tests__/FacultyDetailModal.test.tsx", "frontend/src/components/sections/MultiCampusHierarchyDrawer.tsx", "frontend/src/components/sections/__tests__/MultiCampusHierarchyDrawer.edit.test.tsx", "frontend/src/app/import/page.tsx", "frontend/src/app/import/__tests__/page.test.tsx", "backend/app/api/v1/import_excel.py", "frontend/src/components/sections/BulkMasterDataTools.tsx"],
    "knowledge/decisions.md": ["AGENTS.md", "docs/decisions/canonical-calendar-and-teaching-session-contract.md", "docs/decisions/canonical-session-generation-contract.md", "docs/decisions/academic-policy-approval-lifecycle.md", "docs/decisions/durable-solve-dispatch-reconciler.md", "docs/decisions/timetable-persistence-outcomes.md", "docs/decisions/p05-custom-rule-compiler-boundary.md", "docs/decisions/p07-postgres-fresh-install-baseline.md"],
    "knowledge/investigations.md": ["PROJECT_MEMORY.md", "PROJECT_CURRENT_GATES.md", "REMAINING_BACKEND_REMEDIATION_PLAN_2026-12-01.md", "DATABASE_BACKEND_REMEDIATION_STATUS_2026-11-30.md", "MULTI_COLLEGE_CONFIGURATION_AUDIT_2026-11-30.md", "MULTI_COLLEGE_COMPLETION_PLAN_2026-11-30.md", "MULTI_COLLEGE_IMPLEMENTATION_PLAN.md"],
}
CODE_EXTS = {".py", ".pyi", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".sql", ".toml", ".ini", ".yaml", ".yml", ".json", ".md", ".mdx", ".sh", ".ps1"}
SAFE_ROOT_DOCS = {"AGENTS.md", "README.md", "PRODUCT.md"}
SKIP_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", ".next", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", ".vite", ".codex", ".impeccable",
    "data", "database", "backups", "backup", "logs", "waha_sessions", "files",
    "verification_artifacts", "scratch", ".pytest-p00-p04-agent", "Time Table Data", "time_table", "ACSE_TIMETABLE_V7.xlsx",
    "research", "information", "bin", "phase 0 to 1",
}
SKIP_SUFFIXES = {".env", ".pem", ".key", ".p12", ".pfx", ".sqlite", ".sqlite3", ".db", ".xlsx", ".xls", ".parquet", ".pt", ".pth", ".onnx", ".bin", ".pdf", ".zip", ".junit", ".log"}
SECRET_PATTERNS = [
    re.compile(r"(?i)(\b[A-Z0-9_]*(?:PASSWORD|SECRET|TOKEN|API_KEY|PRIVATE_KEY|SIGNING_KEY|DATABASE_URL|REDIS_URL)[A-Z0-9_]*\b[ \t]*[:=][ \t]*)(['\"]?)[^\s,;#'\"]{8,}"),
    re.compile(r"(?i)(\b(?:api[_-]?key|secret|password|passwd|token|access[_-]?key)\b[ \t]*[:=][ \t]*)(['\"]?)[^\s,;#'\"]{8,}"),
    re.compile(r"(?i)(\bBearer\s+)[A-Za-z0-9._~+/=-]{16,}"),
    re.compile(r"(?i)\b(?:postgres(?:ql)?|redis)://[^/\s:@]+:[^@\s]+@[^/\s]+"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
]
MAX_BYTES = 1_000_000


def git_head() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=3).stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def git_branch() -> str:
    try:
        return subprocess.run(["git", "branch", "--show-current"], cwd=ROOT, capture_output=True, text=True, timeout=3).stdout.strip() or "(detached)"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def connect(timeout: float = 30.0) -> sqlite3.Connection:
    MEMORY.joinpath("state").mkdir(parents=True, exist_ok=True)
    timeout = max(0.05, min(float(timeout), 60.0))
    db = sqlite3.connect(DB, timeout=timeout)
    db.execute(f"PRAGMA busy_timeout={int(timeout * 1000)}")
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, sha256 TEXT NOT NULL, bytes INTEGER NOT NULL,
            language TEXT NOT NULL, indexed_at TEXT NOT NULL, revision TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS file_stats(path TEXT PRIMARY KEY, size INTEGER NOT NULL, mtime_ns INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS symbols(path TEXT NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL,
            line INTEGER NOT NULL, PRIMARY KEY(path,name,line));
        CREATE TABLE IF NOT EXISTS imports(source TEXT NOT NULL, target TEXT NOT NULL,
            PRIMARY KEY(source,target));
        CREATE TABLE IF NOT EXISTS symbol_references(source TEXT NOT NULL, name TEXT NOT NULL,
            line INTEGER NOT NULL, kind TEXT NOT NULL, PRIMARY KEY(source,name,line,kind));
        CREATE INDEX IF NOT EXISTS symbol_references_name ON symbol_references(name);
        CREATE TABLE IF NOT EXISTS resolved_imports(source TEXT NOT NULL, target TEXT NOT NULL,
            PRIMARY KEY(source,target));
        CREATE INDEX IF NOT EXISTS resolved_imports_target ON resolved_imports(target);
        CREATE TABLE IF NOT EXISTS retrieval_cache(cache_key TEXT PRIMARY KEY, generation INTEGER NOT NULL,
            payload TEXT NOT NULL, created_at INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS observed_hashes(path TEXT PRIMARY KEY, sha256 TEXT NOT NULL,
            size INTEGER NOT NULL, mtime_ns INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS knowledge_hash_cache(path TEXT PRIMARY KEY, sha256 TEXT NOT NULL,
            size INTEGER NOT NULL, mtime_ns INTEGER NOT NULL, checked_at INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
    """)
    document_columns = [row[1] for row in db.execute("PRAGMA table_info(documents)")]
    if document_columns != ["path", "filename", "directories", "body"]:
        db.execute("DROP TABLE IF EXISTS documents")
        db.execute("CREATE VIRTUAL TABLE documents USING fts5(path UNINDEXED, filename, directories, body, tokenize='unicode61')")
    return db


def atomic_write(path: Path, text: str) -> None:
    """Replace generated metadata atomically so concurrent readers never see partial files."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=path.parent,
                                         prefix=path.name + ".", suffix=".tmp", delete=False) as handle:
            temp_name = handle.name
            handle.write(text)
        os.replace(temp_name, path)
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)


def hash_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def should_index(path: Path) -> bool:
    try:
        if path.is_symlink() or not path.resolve().is_relative_to(ROOT.resolve()):
            return False
    except (OSError, RuntimeError):
        return False
    rel = path.relative_to(ROOT)
    if rel.parts[:2] == (".github", "skills"):
        return False
    if any(part in SKIP_DIRS or part.startswith(".pytest-tmp") for part in rel.parts[:-1]):
        return False
    name = path.name
    if rel.parts and rel.parts[0] == "models":  # root model-weight directory; retain backend/app/models
        return False
    low = name.lower()
    if low in {".env", ".env.example", ".env.local", ".env.production"} or low.endswith(tuple(SKIP_SUFFIXES)):
        return False
    if rel.parts[0] == ".agents":
        allowed = {".agents/memory/INDEX.md", ".agents/skills/project-memory/SKILL.md", ".agents/skills/timetable-generation-audit/SKILL.md"}
        return (rel.as_posix() in allowed or len(rel.parts) == 4 and rel.parts[:3] == (".agents", "memory", "knowledge")) and path.suffix.lower() == ".md" and path.stat().st_size <= MAX_BYTES
    if len(rel.parts) == 1:
        if name in SAFE_ROOT_DOCS:
            return True
        if low in {"pyproject.toml", "ruff.toml", "pytest.ini", "mypy.ini", "pyrightconfig.json", "makefile", "docker-compose.yml", "docker-compose.prod.yml", "dockerfile", "dockerfile.laya"}:
            return True
    is_requirements = name == "requirements.txt" and rel.parts and rel.parts[0] == "backend"
    is_app_dockerfile = len(rel.parts) == 2 and rel.parts[0] in {"backend", "frontend"} and low == "dockerfile"
    if (path.suffix.lower() not in CODE_EXTS and not is_requirements and not is_app_dockerfile) or path.stat().st_size > MAX_BYTES:
        return False
    if rel.parts[0] == "docs":
        return path.suffix.lower() in {".md", ".mdx"} and not any(w in low for w in ("status", "audit", "report", "plan", "verification", "certification"))
    # Source, tests, migrations, and small configuration only. Generated artifacts and
    # historical status reports are filtered by directory and extension above.
    return True


def source_files() -> list[Path]:
    paths: list[Path] = []
    for base, dirs, names in os.walk(ROOT):
        rel_dir = Path(base).relative_to(ROOT).parts
        if not rel_dir:
            dirs[:] = [d for d in dirs if (d not in SKIP_DIRS and d != "models" and not d.startswith(".pytest-tmp")) or d == ".agents"]
        elif rel_dir and rel_dir[0] == ".agents":
            if rel_dir == (".agents",):
                dirs[:] = [d for d in dirs if d in {"memory", "skills"}]
            elif rel_dir == (".agents", "memory"):
                dirs[:] = [d for d in dirs if d == "knowledge"]
            elif rel_dir == (".agents", "skills"):
                dirs[:] = [d for d in dirs if d in {"project-memory", "timetable-generation-audit"}]
            else:
                dirs[:] = []
        else:
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".pytest-tmp")]
            if rel_dir == (".github",):
                dirs[:] = [d for d in dirs if d != "skills"]
        for name in names:
            p = Path(base) / name
            try:
                if should_index(p):
                    paths.append(p)
            except OSError:
                continue
    ignored = ignored_paths(paths)
    return sorted(path for path in paths if path.relative_to(ROOT).as_posix() not in ignored)


def ignored_paths(paths: list[Path]) -> set[str]:
    """Honor Git ignore rules so ignored local fixtures/exports never enter the index."""
    if not paths:
        return set()
    relative = [path.relative_to(ROOT).as_posix() for path in paths]
    try:
        proc = subprocess.run(
            ["git", "check-ignore", "-z", "--stdin"], cwd=ROOT,
            input=("\0".join(relative) + "\0").encode("utf-8"),
            capture_output=True, timeout=10,
        )
        if proc.returncode in (0, 1):
            return {item.decode("utf-8", errors="replace") for item in proc.stdout.split(b"\0") if item}
    except (OSError, subprocess.SubprocessError):
        pass
    return set()


def redact(text: str) -> str:
    for pattern in SECRET_PATTERNS:
        if "PRIVATE KEY" in pattern.pattern:
            text = pattern.sub("[REDACTED PRIVATE KEY]", text)
        else:
            text = pattern.sub(lambda m: (m.group(1) if m.lastindex else "") + (m.group(2) if m.lastindex and m.lastindex >= 2 else "") + "[REDACTED]", text)
    return text


def parse_symbols(path: Path, text: str) -> tuple[list[tuple[str, str, int]], list[str]]:
    symbols: list[tuple[str, str, int]] = []
    imports: set[str] = set()
    if path.suffix.lower() in {".py", ".pyi"}:
        try:
            tree = ast.parse(text)
            def visit_scope(nodes: list[ast.stmt], scope: str = "") -> None:
                for node in nodes:
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        kind = "class" if isinstance(node, ast.ClassDef) else "function"
                        symbols.append((node.name, kind, node.lineno))
                        if scope:
                            symbols.append((f"{scope}.{node.name}", kind, node.lineno))
                        if isinstance(node, ast.ClassDef):
                            visit_scope(node.body, f"{scope}.{node.name}".strip("."))
                        # Function-local declarations are intentionally excluded from
                        # the module/class symbol catalog to avoid noisy locals.
                    elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                        value = node.value
                        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                        for target in targets:
                            names = [child.id for child in ast.walk(target) if isinstance(child, ast.Name)]
                            for name in names:
                                symbols.append((name, "variable", getattr(node, "lineno", 1)))
                                if scope:
                                    symbols.append((f"{scope}.{name}", "variable", getattr(node, "lineno", 1)))
                    elif isinstance(node, ast.Import):
                        imports.update(a.name for a in node.names)
                    elif isinstance(node, ast.ImportFrom):
                        prefix = "." * node.level
                        if node.module:
                            imports.add(prefix + node.module)
                        else:
                            imports.update(prefix + alias.name for alias in node.names if alias.name != "*")

            visit_scope(tree.body)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imports.update(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    prefix = "." * node.level
                    if node.module:
                        imports.add(prefix + node.module)
                    else:
                        imports.update(prefix + alias.name for alias in node.names if alias.name != "*")
        except SyntaxError:
            pass
    elif path.suffix.lower() in {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}:
        for match in re.finditer(r"(?m)^\s*(?:export\s+)?(?:async\s+)?(function|class|interface|type|enum|const|let|var)\s+([A-Za-z_$][\w$]*)", text):
            symbols.append((match.group(2), match.group(1), text.count("\n", 0, match.start()) + 1))
        declared_lines = {line for _name, _kind, line in symbols}
        method_pattern = re.compile(
            r"(?m)^\s{2,}(?:(?:public|private|protected|static|async|override|readonly|get|set)\s+)*"
            r"([A-Za-z_$][\w$]*)\s*(?:<[^>\n]+>)?\s*\([^\n]*\)\s*(?::[^\n{]+)?\s*\{"
        )
        for match in method_pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            if line not in declared_lines and match.group(1) not in {"if", "for", "while", "switch", "catch"}:
                symbols.append((match.group(1), "method", line))
        imports.update(re.findall(r"(?m)^\s*(?:import|export).*?from\s*['\"]([^'\"]+)['\"]", text))
        imports.update(re.findall(r"\bimport\s*\(\s*['\"]([^'\"]+)['\"]\s*\)", text))
        imports.update(re.findall(r"\brequire\s*\(\s*['\"]([^'\"]+)['\"]\s*\)", text))
    return symbols, sorted(imports)


def _call_target(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _call_target(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return None


def parse_references(path: Path, text: str) -> list[tuple[str, int, str]]:
    """Collect conservative lexical references; these are navigation edges, not proof of calls."""
    refs: set[tuple[str, int, str]] = set()
    if path.suffix.lower() in {".py", ".pyi"}:
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return []

        class Visitor(ast.NodeVisitor):
            def visit_Call(self, node: ast.Call) -> None:
                name = _call_target(node.func)
                if name:
                    refs.add((name, node.lineno, "call"))
                    refs.add((name.rsplit(".", 1)[-1], node.lineno, "call"))
                self.generic_visit(node)

            def visit_Name(self, node: ast.Name) -> None:
                if isinstance(node.ctx, ast.Load):
                    refs.add((node.id, node.lineno, "reference"))

        Visitor().visit(tree)
    elif path.suffix.lower() in {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}:
        for match in re.finditer(r"\b([A-Za-z_$][\w$]*)\s*\(", text):
            refs.add((match.group(1), text.count("\n", 0, match.start()) + 1, "call"))
    return sorted(refs)


def load_ts_aliases() -> list[tuple[str, list[str], str]]:
    aliases: list[tuple[str, list[str], str]] = []
    for config_rel in ("frontend/tsconfig.json", "frontend/jsconfig.json", "tsconfig.json", "jsconfig.json"):
        config = ROOT / config_rel
        if not config.is_file():
            continue
        try:
            raw = config.read_text(encoding="utf-8")
            raw = re.sub(r"/\*.*?\*/", "", raw, flags=re.S)
            raw = re.sub(r"(?m)^\s*//.*?$", "", raw)
            data = json.loads(raw)
        except (OSError, json.JSONDecodeError):
            continue
        options = data.get("compilerOptions", {})
        base = (config.parent / options.get("baseUrl", ".")).resolve()
        for pattern, targets in options.get("paths", {}).items():
            if not isinstance(targets, list):
                continue
            aliases.append((pattern.replace("\\", "/"), [str(x).replace("\\", "/") for x in targets], base.relative_to(ROOT.resolve()).as_posix()))
    return aliases


def resolve_import_target(source: str, specifier: str, known_paths: set[str], aliases: list[tuple[str, list[str], str]] | None = None) -> str | None:
    """Resolve common Python and JS/TS import forms; dynamic/runtime edges remain unknown."""
    source_path = Path(source)
    candidates: list[str] = []
    suffixes = (".py", ".pyi", "/__init__.py") if source.endswith(('.py', '.pyi')) else (
        ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".d.ts",
        "/index.ts", "/index.tsx", "/index.js", "/index.jsx")
    if specifier.startswith(".") and not source.endswith(('.py', '.pyi')):
        base = posixpath.normpath(posixpath.join(posixpath.dirname(source), specifier))
        candidates.extend([base, *(base + ext for ext in suffixes)])
    elif specifier.startswith("."):
        level = len(specifier) - len(specifier.lstrip("."))
        package = source_path.parent
        if source_path.name == "__init__.py":
            package = source_path.parent
        for _ in range(max(level - 1, 0)):
            package = package.parent
        tail = specifier[level:].replace(".", "/")
        base = posixpath.normpath(posixpath.join(package.as_posix(), tail))
        candidates.extend([base, *(base + ext for ext in suffixes)])
    elif specifier.startswith("@/"):
        base = posixpath.normpath(posixpath.join("frontend/src", specifier[2:]))
        candidates.extend([base, *(base + ext for ext in suffixes)])
    else:
        base = specifier.replace(".", "/")
        candidates.extend([base, *(base + ext for ext in suffixes)])
        candidates.extend(["backend/" + item for item in list(candidates)])
        if source.startswith("frontend/"):
            candidates.extend(["frontend/src/" + item for item in list(candidates)])
    for pattern, targets, base_dir in aliases or []:
        if "*" in pattern:
            prefix, suffix = pattern.split("*", 1)
            if not (specifier.startswith(prefix) and specifier.endswith(suffix)):
                continue
            middle = specifier[len(prefix):len(specifier) - len(suffix) if suffix else None]
        elif specifier == pattern:
            middle = ""
        else:
            continue
        for target in targets:
            target_prefix, _, target_suffix = target.partition("*")
            base = posixpath.normpath(posixpath.join(base_dir, target_prefix, middle, target_suffix))
            candidates.extend([base, *(base + ext for ext in suffixes)])
    return next((candidate for candidate in candidates if candidate in known_paths), None)


def rebuild_resolved_imports(db: sqlite3.Connection, known_paths: set[str]) -> None:
    db.execute("DELETE FROM resolved_imports")
    edges = []
    aliases = load_ts_aliases()
    for source, specifier in db.execute("SELECT source,target FROM imports ORDER BY source,target"):
        target = resolve_import_target(source, specifier, known_paths, aliases)
        if target and target != source:
            edges.append((source, target))
    db.executemany("INSERT OR IGNORE INTO resolved_imports VALUES(?,?)", edges)


def update(incremental_paths: set[str] | None = None, preloaded: dict[str, bytes] | None = None,
           removed_paths: set[str] | None = None) -> dict[str, int | float | str]:
    start = time.perf_counter()
    if incremental_paths is None:
        all_files = source_files()
        current_paths = {path.relative_to(ROOT).as_posix() for path in all_files}
        files = all_files
    else:
        files = []
        for rel in incremental_paths:
            path = ROOT / Path(rel)
            try:
                if path.is_file() and should_index(path):
                    files.append(path)
            except OSError:
                continue
        current_paths = None
    db = connect()
    db.execute("BEGIN IMMEDIATE")
    old = dict(db.execute("SELECT path,sha256 FROM files"))
    indexed_parser = db.execute("SELECT value FROM metadata WHERE key='indexer_sha256'").fetchone()
    force_reparse = not indexed_parser or indexed_parser[0] != hash_file(Path(__file__))
    changed = skipped = symbols_count = dependency_count = 0
    revision = git_head()
    branch = git_branch()
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        try:
            raw = preloaded[rel] if preloaded and rel in preloaded else path.read_bytes()
            stat = path.stat()
        except OSError:
            continue
        digest = hashlib.sha256(raw).hexdigest()
        db.execute("INSERT OR REPLACE INTO file_stats VALUES(?,?,?)", (rel, stat.st_size, stat.st_mtime_ns))
        document_exists = db.execute("SELECT 1 FROM documents WHERE path=?", (rel,)).fetchone() is not None
        if old.get(rel) == digest and document_exists and not force_reparse:
            skipped += 1
            continue
        try:
            content = raw.decode("utf-8")
        except UnicodeDecodeError:
            cur = db.cursor()
            cur.execute("DELETE FROM documents WHERE path=?", (rel,))
            cur.execute("DELETE FROM symbols WHERE path=?", (rel,))
            cur.execute("DELETE FROM imports WHERE source=?", (rel,))
            cur.execute("DELETE FROM symbol_references WHERE source=?", (rel,))
            cur.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?,datetime('now'),?)", (rel, digest, len(raw), "unreadable", revision))
            changed += 1
            continue
        content = redact(content)
        sym, deps = parse_symbols(path, content)
        language = path.suffix.lower().lstrip(".")
        cur = db.cursor()
        cur.execute("DELETE FROM documents WHERE path=?", (rel,))
        cur.execute("INSERT INTO documents(path,filename,directories,body) VALUES(?,?,?,?)", (rel, Path(rel).stem, "/".join(Path(rel).parts[:-1]), content))
        cur.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?,datetime('now'),?)", (rel, digest, len(raw), language, revision))
        cur.execute("DELETE FROM symbols WHERE path=?", (rel,))
        cur.executemany("INSERT OR IGNORE INTO symbols VALUES(?,?,?,?)", [(rel, *item) for item in sym])
        cur.execute("DELETE FROM imports WHERE source=?", (rel,))
        cur.executemany("INSERT OR IGNORE INTO imports VALUES(?,?)", [(rel, d) for d in deps])
        cur.execute("DELETE FROM symbol_references WHERE source=?", (rel,))
        cur.executemany("INSERT OR IGNORE INTO symbol_references VALUES(?,?,?,?)", [(rel, name, line, kind) for name, line, kind in parse_references(path, content)])
        changed += 1
        symbols_count += len(sym)
        dependency_count += len(deps)
    stale = ([p for p in old if p not in current_paths] if current_paths is not None
             else sorted((removed_paths or set()) & set(old)))
    if stale:
        db.executemany("DELETE FROM documents WHERE path=?", [(p,) for p in stale])
        db.executemany("DELETE FROM files WHERE path=?", [(p,) for p in stale])
        db.executemany("DELETE FROM symbols WHERE path=?", [(p,) for p in stale])
        db.executemany("DELETE FROM imports WHERE source=?", [(p,) for p in stale])
        db.executemany("DELETE FROM symbol_references WHERE source=?", [(p,) for p in stale])
        db.executemany("DELETE FROM resolved_imports WHERE source=? OR target=?", [(p, p) for p in stale])
        db.executemany("DELETE FROM file_stats WHERE path=?", [(p,) for p in stale])
    if changed or stale or db.execute("SELECT count(*) FROM resolved_imports").fetchone()[0] == 0:
        known_paths = {r[0] for r in db.execute("SELECT path FROM files")}
        rebuild_resolved_imports(db, known_paths)
    old_revision = db.execute("SELECT value FROM metadata WHERE key='indexed_revision'").fetchone()
    old_branch = db.execute("SELECT value FROM metadata WHERE key='indexed_branch'").fetchone()
    old_generation = db.execute("SELECT value FROM metadata WHERE key='source_generation'").fetchone()
    generation = int(old_generation[0]) if old_generation else 0
    if changed or stale or not old_revision or old_revision[0] != revision or not old_branch or old_branch[0] != branch:
        generation += 1
        db.execute("DELETE FROM retrieval_cache")
    db.execute("INSERT OR REPLACE INTO metadata VALUES('source_generation',?)", (str(generation),))
    db.execute("INSERT OR REPLACE INTO metadata VALUES('indexed_revision',?)", (revision,))
    db.execute("INSERT OR REPLACE INTO metadata VALUES('indexed_branch',?)", (branch,))
    if incremental_paths is None:
        db.execute("INSERT OR REPLACE INTO metadata VALUES('last_full_hash_audit',?)", (str(int(time.time())),))
    db.execute("INSERT OR REPLACE INTO metadata VALUES('updated_at',datetime('now'))")
    totals = {"files": len(files), "changed": changed, "unchanged": skipped, "removed": len(stale),
              "symbols_updated": symbols_count, "imports_updated": dependency_count,
              "elapsed_seconds": round(time.perf_counter() - start, 3), "revision": revision}
    write_maps(db, totals)
    db.commit()
    db.close()
    return totals


def write_maps(db: sqlite3.Connection, stats: dict) -> None:
    rows = db.execute("SELECT path,language,bytes FROM files ORDER BY path").fetchall()
    topdirs = Counter(path.split("/", 1)[0] if "/" in path else "(root)" for path, _, _ in rows)
    sections = ["# Repository map (generated)", "", f"Indexed files: {len(rows)}. Source revision: `{stats.get('revision', 'unknown')}`. Source-index pass: {stats.get('elapsed_seconds', '?')}s (map generation excluded).",
                "Generated from current files; use `status` to detect changes. This map is navigation aid, not runtime proof.", "", "## Top-level areas", ""]
    sections.extend(f"- `{folder}/` — {count} indexed files" for folder, count in sorted(topdirs.items()))
    sections.extend(["", "## Key entry points (verified by source paths)", "",
                     "- FastAPI application setup: `backend/main.py`; route registration: `backend/app/api/v1/router.py`.",
                     "- Wizard scheduling endpoint: `backend/app/api/v1/wizard_solve.py`.",
                     "- Solver implementation: `backend/solver/csat_solver.py`; repair/search implementations are separate modules.",
                     "- Persistence/session boundary: `backend/app/core/database.py`; models: `backend/app/models/`; migrations: `backend/alembic/`.",
                     "- Frontend route tree: `frontend/src/app/`; shared API/types: `frontend/src/lib/`.", ""])
    atomic_write(CODEMAP, "\n".join(sections) + "\n")
    symbols = db.execute("SELECT path,name,kind,line FROM symbols ORDER BY path,line,name").fetchall()
    out = ["# Symbol catalog (generated)", "", f"Symbols: {len(symbols)}. Source revision: `{stats.get('revision', 'unknown')}`. Generated from Python AST and TypeScript/JavaScript declarations.",
           "Search with `project_memory.py symbols <query>` or use indexed full-text search.", ""]
    groups: dict[str, list[tuple[str, str, int]]] = {}
    for path, name, kind, line in symbols:
        groups.setdefault(path, []).append((name, kind, line))
    for path, entries in groups.items():
        out.append(f"## `{path}`")
        out.append("; ".join(f"`{name}` ({kind}, L{line})" for name, kind, line in entries[:40]))
        if len(entries) > 40:
            out.append(f"; … {len(entries)-40} additional symbols")
        out.append("")
    atomic_write(MEMORY / "SYMBOLS.md", "\n".join(out) + "\n")
    models = ROOT / "backend" / "app" / "models"
    schema_rows: list[tuple[str, str, str, list[str]]] = []
    if models.exists():
        for model_file in sorted(models.glob("*.py")):
            try:
                tree = ast.parse(model_file.read_text(encoding="utf-8"))
            except (OSError, SyntaxError, UnicodeDecodeError):
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef):
                    columns: list[str] = []
                    table_name = None
                    for item in node.body:
                        if isinstance(item, (ast.Assign, ast.AnnAssign)):
                            targets = item.targets if isinstance(item, ast.Assign) else [item.target]
                            value = item.value
                            if any(isinstance(t, ast.Name) and t.id == "__tablename__" for t in targets) and isinstance(value, ast.Constant) and isinstance(value.value, str):
                                table_name = value.value
                            if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id in {"Column", "mapped_column"}:
                                attr = next((t.id for t in targets if isinstance(t, ast.Name)), "?")
                                columns.append(attr)
                    if table_name:
                        schema_rows.append((table_name, node.name, model_file.relative_to(ROOT).as_posix(), columns))
    schema = ["# ORM schema map (generated)", "", f"Source revision: `{stats.get('revision', 'unknown')}`. Extracted from model `__tablename__` and direct SQLAlchemy `Column`/`mapped_column` declarations. This is an ORM source inventory, not a live database schema or migration-state assertion.", ""]
    schema.extend(f"- `{table}` — `{model}` in `{path}`; fields: {', '.join(f'`{column}`' for column in columns) if columns else '(inherited or no direct columns found)'}" for table, model, path, columns in sorted(schema_rows))
    atomic_write(MEMORY / "SCHEMAS.md", "\n".join(schema) + "\n")
    edges = db.execute("SELECT source,target FROM resolved_imports ORDER BY source,target").fetchall()
    dep_lines = ["# Import and dependency map (generated)", "", f"Source revision: `{stats.get('revision', 'unknown')}`. Lexical import inventory from Python AST and conservative TypeScript/JavaScript import patterns. Resolved internal edges are best-effort static imports; dynamic imports and runtime registration are not represented.", "", f"Recorded import declarations: {db.execute('SELECT count(*) FROM imports').fetchone()[0]}; resolved internal file edges: {len(edges)}.", "", "## Frequently imported module specifiers", ""]
    dep_lines.extend(f"- `{target}` — referenced by {count} source files" for target, count in db.execute("SELECT target,count(DISTINCT source) AS n FROM imports GROUP BY target ORDER BY n DESC,target LIMIT 100"))
    dep_lines.extend(["", "## Sample resolved internal imports", ""])
    dep_lines.extend(f"- `{source}` -> `{target}`" for source, target in edges[:300])
    atomic_write(MEMORY / "DEPENDENCIES.md", "\n".join(dep_lines) + "\n")
    config_sources = ["backend/app/core/config.py", "backend/requirements.txt", "frontend/package.json", "docker-compose.yml", "docker-compose.prod.yml", ".env.example"]
    env_example = ROOT / ".env.example"
    env_keys = []
    if env_example.is_file():
        for line in env_example.read_text(encoding="utf-8", errors="replace").splitlines():
            match = re.match(r"^\s*([A-Z][A-Z0-9_]+)\s*=", line)
            if match:
                env_keys.append(match.group(1))
    service_names = []
    for compose in (ROOT / "docker-compose.yml", ROOT / "docker-compose.prod.yml"):
        if compose.is_file():
            in_services = False
            for line in compose.read_text(encoding="utf-8", errors="replace").splitlines():
                if re.match(r"^services:\s*$", line):
                    in_services = True
                elif in_services and re.match(r"^[^\s#].*:\s*$", line):
                    in_services = False
                elif in_services and re.match(r"^  [A-Za-z0-9_-]+:\s*$", line):
                    service_names.append(line.strip()[:-1])
    config_lines = ["# Configuration and dependency map (generated)", "", f"Source revision: `{stats.get('revision', 'unknown')}`. Inventory contains source paths, service names, and example environment variable names only. It never copies environment values or resolved Compose configuration.", "", "## Configuration owners", ""]
    config_lines.extend(f"- `{rel}`" for rel in config_sources if (ROOT / rel).is_file())
    config_lines.extend(["", "## Compose service names", ""])
    config_lines.extend(f"- `{name}`" for name in sorted(set(service_names)))
    config_lines.extend(["", "## Example environment variable names (`.env.example`)", ""])
    config_lines.extend(f"- `{name}`" for name in sorted(set(env_keys)))
    atomic_write(CONFIG_MAP, "\n".join(config_lines) + "\n")
    generated = (CODEMAP, MEMORY / "SYMBOLS.md", MEMORY / "SCHEMAS.md", MEMORY / "DEPENDENCIES.md", CONFIG_MAP)
    for path in generated:
        key = "generated:" + path.name
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        db.execute("INSERT OR REPLACE INTO metadata VALUES(?,?)", (key, digest))
    indexer_hash = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    db.execute("INSERT OR REPLACE INTO metadata VALUES('indexer_sha256',?)", (indexer_hash,))
    env_hash = hashlib.sha256(env_example.read_bytes()).hexdigest() if env_example.is_file() else "missing"
    db.execute("INSERT OR REPLACE INTO metadata VALUES('config_input_sha256',?)", (env_hash,))
    retrieval_path = MEMORY / "scripts" / "retrieval.py"
    retrieval_hash = hashlib.sha256(retrieval_path.read_bytes()).hexdigest() if retrieval_path.is_file() else "missing"
    db.execute("INSERT OR REPLACE INTO metadata VALUES('retrieval_sha256',?)", (retrieval_hash,))
    benchmark_path = MEMORY / "scripts" / "benchmark.py"
    benchmark_hash = hashlib.sha256(benchmark_path.read_bytes()).hexdigest() if benchmark_path.is_file() else "missing"
    db.execute("INSERT OR REPLACE INTO metadata VALUES('benchmark_sha256',?)", (benchmark_hash,))
    if SOURCES.is_file():
        manifest = json.loads(SOURCES.read_text(encoding="utf-8"))
        for note, entry in manifest.get("notes", {}).items():
            note_path = MEMORY / note
            if note_path.is_file() and "note_sha256" not in entry:
                entry["note_sha256"] = hashlib.sha256(note_path.read_bytes()).hexdigest()
                entry["note_hash_captured_on"] = time.strftime("%Y-%m-%d")
        atomic_write(SOURCES, json.dumps(manifest, indent=2) + "\n")
    db.commit()


def search(query: str, limit: int = 8) -> list[tuple[str, str, float]]:
    db = connect()
    terms = [t for t in re.findall(r"[\w.-]+", query) if t]
    if not terms:
        return []
    # Quote each term: user punctuation cannot become FTS syntax.
    match = " AND ".join('"' + t.replace('"', '""') + '"' for t in terms[:12])
    try:
        rows = db.execute("SELECT path, snippet(documents,3,'','', ' … ',24), bm25(documents,0.0,4.0,2.0,1.0) FROM documents WHERE documents MATCH ? ORDER BY bm25(documents,0.0,4.0,2.0,1.0) LIMIT ?", (match, min(limit * 5, 250))).fetchall()
    except sqlite3.OperationalError:
        rows = []
    db.close()
    def source_priority(path: str) -> int:
        if path.startswith(("backend/app/", "backend/solver/", "backend/parser/", "backend/tasks/", "frontend/src/")):
            return 0
        if "/tests/" in path or path.startswith("frontend/") and ("test" in path or "spec" in path):
            return 2
        if path.startswith(("docs/", "scripts/", "backend/scripts/")):
            return 3
        return 1
    return sorted(rows, key=lambda row: (source_priority(row[0]), row[2]))[:limit]


def find_symbols(query: str, limit: int = 30) -> list[tuple[str, str, str, int]]:
    db = connect()
    rows = db.execute("SELECT path,name,kind,line FROM symbols WHERE name LIKE ? ORDER BY path,line LIMIT ?", (f"%{query}%", max(1, min(limit, 200)))).fetchall()
    db.close()
    return rows


def retrieve(query: str, limit: int = 8) -> list[tuple[str, str, str]]:
    """One-command hybrid retrieval: exact declarations first, then FTS snippets."""
    declarations = find_symbols(query, limit)
    snippets = search(query, limit)
    results: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for path, name, kind, line in declarations:
        if path not in seen:
            results.append((path, f"{kind} {name} at line {line}", "symbol"))
            seen.add(path)
    for path, snippet, _score in snippets:
        if path not in seen:
            results.append((path, snippet, "fts"))
            seen.add(path)
    return results[:max(1, min(limit, 50))]


def status() -> dict:
    db = connect()
    indexed = dict(db.execute("SELECT path,sha256 FROM files"))
    indexed_rev = db.execute("SELECT value FROM metadata WHERE key='indexed_revision'").fetchone()
    expected_generated = dict(db.execute("SELECT key,value FROM metadata WHERE key LIKE 'generated:%'"))
    expected_indexer = db.execute("SELECT value FROM metadata WHERE key='indexer_sha256'").fetchone()
    expected_config = db.execute("SELECT value FROM metadata WHERE key='config_input_sha256'").fetchone()
    expected_retrieval = db.execute("SELECT value FROM metadata WHERE key='retrieval_sha256'").fetchone()
    expected_benchmark = db.execute("SELECT value FROM metadata WHERE key='benchmark_sha256'").fetchone()
    db.close()
    current: dict[str, str] = {}
    for path in source_files():
        try:
            current[path.relative_to(ROOT).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            continue
    changed = sorted(p for p, h in current.items() if indexed.get(p) != h)
    removed = sorted(set(indexed) - set(current))
    generated_stale = []
    for key, expected in expected_generated.items():
        path = MEMORY / key.split(":", 1)[1]
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            generated_stale.append(path.name)
    current_indexer = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    indexer_stale = not expected_indexer or expected_indexer[0] != current_indexer
    retrieval_path = MEMORY / "scripts" / "retrieval.py"
    current_retrieval = hashlib.sha256(retrieval_path.read_bytes()).hexdigest() if retrieval_path.is_file() else "missing"
    retrieval_stale = not expected_retrieval or expected_retrieval[0] != current_retrieval
    benchmark_path = MEMORY / "scripts" / "benchmark.py"
    current_benchmark = hashlib.sha256(benchmark_path.read_bytes()).hexdigest() if benchmark_path.is_file() else "missing"
    benchmark_stale = not expected_benchmark or expected_benchmark[0] != current_benchmark
    env_example = ROOT / ".env.example"
    current_config = hashlib.sha256(env_example.read_bytes()).hexdigest() if env_example.is_file() else "missing"
    config_stale = not expected_config or expected_config[0] != current_config
    current_revision = git_head()
    current_branch = git_branch()
    indexed_branch = db_value("indexed_branch")
    revision_changed = not indexed_rev or indexed_rev[0] != current_revision
    branch_changed = not indexed_branch or indexed_branch != current_branch
    knowledge_stale = []
    modified_notes = []
    if SOURCES.exists():
        try:
            manifest = json.loads(SOURCES.read_text(encoding="utf-8"))
            if not isinstance(manifest, dict) or not isinstance(manifest.get("notes"), dict):
                raise ValueError("manifest must contain a notes object")
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            manifest = {"notes": {}}
            knowledge_stale = [{"note": "SOURCES.json", "changed_sources": [], "missing_sources": [f"invalid source manifest: {type(exc).__name__}"]}]
        missing_note_entries = sorted(set(KNOWLEDGE_SOURCES) - set(manifest.get("notes", {})))
        for note, entry in manifest.get("notes", {}).items():
            if not isinstance(entry, dict) or not isinstance(entry.get("sources", {}), dict):
                knowledge_stale.append({"note": note, "changed_sources": [], "missing_sources": ["invalid note entry"]})
                continue
            changed_sources = []
            missing_sources = []
            untracked_sources = sorted(set(KNOWLEDGE_SOURCES.get(note, [])) - set(entry.get("sources", {})))
            for rel, expected in entry.get("sources", {}).items():
                path = ROOT / rel
                if not path.is_file():
                    missing_sources.append(rel)
                elif hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                    changed_sources.append(rel)
            if changed_sources or missing_sources or untracked_sources:
                knowledge_stale.append({"note": note, "changed_sources": changed_sources, "missing_sources": missing_sources, "untracked_sources": untracked_sources})
            note_path = MEMORY / note
            expected_note = entry.get("note_sha256")
            if note_path.is_file() and expected_note and hashlib.sha256(note_path.read_bytes()).hexdigest() != expected_note:
                modified_notes.append(note)
        for note in missing_note_entries:
            knowledge_stale.append({"note": note, "changed_sources": [], "missing_sources": [], "untracked_sources": ["missing manifest entry"]})
    else:
        knowledge_stale = [{"note": "SOURCES.json", "changed_sources": [], "missing_sources": ["source hash manifest not initialized"]}]
    return {"indexed_revision": indexed_rev[0] if indexed_rev else None, "current_revision": current_revision,
            "indexed_branch": indexed_branch, "current_branch": current_branch,
            "revision_changed": revision_changed, "branch_changed": branch_changed,
            "indexed_files": len(indexed), "source_files": len(current), "stale_or_new": changed[:80],
            "removed": removed[:80], "stale_count": len(changed), "removed_count": len(removed),
            "generated_maps_stale": generated_stale, "indexer_stale": indexer_stale,
            "retrieval_stale": retrieval_stale, "benchmark_stale": benchmark_stale,
            "config_inputs_stale": config_stale, "stale_knowledge_notes": knowledge_stale,
            "modified_knowledge_notes": modified_notes}


def db_value(key: str) -> str | None:
    db = connect()
    row = db.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
    db.close()
    return row[0] if row else None


def duplicates() -> list[tuple[str, list[str]]]:
    db = connect()
    groups = db.execute("SELECT sha256,group_concat(path,char(10)) FROM files GROUP BY sha256 HAVING count(*)>1 ORDER BY count(*) DESC").fetchall()
    db.close()
    return [(digest, paths.split("\n")) for digest, paths in groups]


POLARITY_PATTERNS = (
    ("disabled", re.compile(r"\bdisabled\b", re.I)), ("enabled", re.compile(r"\benabled\b", re.I)),
    ("unwired", re.compile(r"\bunwired\b|\bnot\s+wired\b", re.I)), ("wired", re.compile(r"(?<!not )\bwired\b", re.I)),
    ("not_invoked", re.compile(r"\bnot\s+(?:invoked|called|used)\b", re.I)),
    ("invoked", re.compile(r"\b(?:invoked|called|used)\b", re.I)),
    ("failed", re.compile(r"\bfailed\b|\bfailure\b", re.I)), ("passed", re.compile(r"\bpassed\b|\bsuccessful\b", re.I)),
    ("unverified", re.compile(r"\bunverified\b|\bnot\s+verified\b", re.I)),
    ("verified", re.compile(r"(?<!un)\bverified\b", re.I)),
)
POLARITY_PAIRS = {frozenset(("disabled", "enabled")), frozenset(("unwired", "wired")),
                  frozenset(("not_invoked", "invoked")), frozenset(("failed", "passed")),
                  frozenset(("unverified", "verified"))}


def audit_knowledge() -> dict:
    """Find exact repeated claims and explicit polarity conflicts; all are review candidates."""
    exact: dict[str, list[dict[str, str | int]]] = {}
    normalized_claims: dict[str, list[dict[str, str | int]]] = {}
    for note in KNOWLEDGE_SOURCES:
        path = MEMORY / note
        if not path.is_file():
            continue
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            claim = re.sub(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)", "", line).strip()
            plain = re.sub(r"[`*_>#]", "", claim).lower()
            normalized = re.sub(r"\s+", " ", re.sub(r"[^\w]+", " ", plain)).strip()
            if len(normalized) < 28 or normalized.startswith(("evidence status", "source hashes")):
                continue
            item = {"note": note, "line": line_number, "claim": claim}
            exact.setdefault(normalized, []).append(item)
            for label, pattern in POLARITY_PATTERNS:
                if pattern.search(plain):
                    base = re.sub(r"\s+", " ", pattern.sub(" <polarity> ", plain)).strip()
                    normalized_claims.setdefault(base, []).append({**item, "polarity": label})
                    break
    repeated = [rows for rows in exact.values() if len({row["note"] for row in rows}) > 1]
    conflicts = []
    for rows in normalized_claims.values():
        polarities = {str(row["polarity"]) for row in rows}
        if len(polarities) > 1 and any(pair <= polarities for pair in POLARITY_PAIRS):
            conflicts.append(rows)
    state = status()
    return {
        "duplicate_claim_candidates": repeated,
        "contradiction_candidates_for_human_review": conflicts,
        "stale_source_notes": state["stale_knowledge_notes"],
        "modified_note_content": state["modified_knowledge_notes"],
        "automatic_resolution": False,
    }


def initialize_manifest() -> None:
    if SOURCES.exists():
        raise SystemExit("SOURCES.json already exists; use attest only after reviewing the note's source files.")
    manifest = {"schema_version": 1, "notes": {}}
    for note, paths in KNOWLEDGE_SOURCES.items():
        note_path = MEMORY / note
        manifest["notes"][note] = {"sources": {rel: hashlib.sha256((ROOT / rel).read_bytes()).hexdigest() for rel in paths}, "note_sha256": hashlib.sha256(note_path.read_bytes()).hexdigest(), "baseline_captured_on": time.strftime("%Y-%m-%d"), "revision": git_head(), "attested_on": None, "review_policy": "Source hashes flag drift; changes require manual review and explicit re-attestation."}
    atomic_write(SOURCES, json.dumps(manifest, indent=2) + "\n")


def attest(note: str) -> None:
    manifest = json.loads(SOURCES.read_text(encoding="utf-8"))
    if note not in manifest.get("notes", {}):
        raise SystemExit(f"Unknown curated note: {note}")
    entry = manifest["notes"][note]
    for rel in KNOWLEDGE_SOURCES[note]:
        path = ROOT / rel
        if not path.is_file():
            raise SystemExit(f"Cannot attest; source is missing: {rel}")
        entry["sources"][rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    note_path = MEMORY / note
    entry["note_sha256"] = hashlib.sha256(note_path.read_bytes()).hexdigest()
    entry["attested_on"] = time.strftime("%Y-%m-%d")
    entry["revision"] = git_head()
    atomic_write(SOURCES, json.dumps(manifest, indent=2) + "\n")


def main() -> int:
    # Keep JSON/snippet output valid from cp1252 PowerShell and redirected Codex
    # terminals when source text contains Unicode (for example the ≈ banner).
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(errors="backslashreplace")
            except (OSError, ValueError):
                pass
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("update", help="Incrementally refresh source index and generated maps")
    sub.add_parser("status", help="Detect changed, added, removed files and revision drift")
    q = sub.add_parser("search", help="Search current indexed source using SQLite FTS5")
    q.add_argument("query", nargs="+")
    q.add_argument("--limit", type=int, default=8)
    sy = sub.add_parser("symbols", help="Find declarations from AST/TypeScript symbol catalog")
    sy.add_argument("query")
    sy.add_argument("--limit", type=int, default=30)
    rt = sub.add_parser("retrieve", help="Hybrid symbol and full-text retrieval in one invocation")
    rt.add_argument("query", nargs="+")
    rt.add_argument("--mode", choices=("minimal", "compact", "standard", "deep", "audit"), default="standard")
    rt.add_argument("--budget-tokens", type=int, help="Approximate output-token budget; not a Codex tokenizer measurement")
    rt.add_argument("--no-sync", action="store_true", help="Skip automatic freshness scan (advanced; may return stale context)")
    rt.add_argument("--no-cache", action="store_true", help="Skip safe query-result cache")
    rt.add_argument("--json", action="store_true", help="Return context plus measurement metadata as JSON")
    dp = sub.add_parser("deps", help="Show recorded imports for one indexed file")
    dp.add_argument("path", help="Repository-relative path")
    dp.add_argument("--incoming", action="store_true", help="Show resolved importers of this module")
    dp.add_argument("--affected-tests", action="store_true", help="Find likely tests transitively importing this module")
    sub.add_parser("duplicates", help="List identical indexed file contents")
    sub.add_parser("knowledge-audit", help="Find repeated/contradictory note candidates and source drift")
    sub.add_parser("init-manifest", help="Create initial source hashes for curated notes")
    at = sub.add_parser("attest", help="Update a note's source hashes after manual review")
    at.add_argument("note", help="Knowledge note path, for example knowledge/generation.md")
    at.add_argument("--confirm-reviewed", action="store_true", required=True, help="Required assertion that all listed source files were reviewed")
    args = ap.parse_args()
    if args.cmd == "update":
        print(json.dumps(update(), indent=2))
    elif args.cmd == "status":
        info = status()
        print(json.dumps(info, indent=2))
        return int(bool(info["stale_count"] or info["removed_count"] or info["generated_maps_stale"] or info["indexer_stale"] or info.get("retrieval_stale") or info.get("benchmark_stale") or info["config_inputs_stale"] or info["stale_knowledge_notes"] or info["modified_knowledge_notes"] or info.get("revision_changed") or info.get("branch_changed")))
    elif args.cmd == "search":
        from retrieval import ensure_synced
        ensure_synced()
        hits = search(" ".join(args.query), max(1, min(args.limit, 50)))
        for path, snippet, score in hits:
            print(f"{path}\t{snippet.replace(chr(10), ' ')}\t{score:.4f}")
        if not hits:
            print("No matches. Refresh the index or broaden the query.")
    elif args.cmd == "symbols":
        from retrieval import ensure_synced
        ensure_synced()
        for path, name, kind, line in find_symbols(args.query, args.limit):
            print(f"{path}:{line}\t{kind}\t{name}")
    elif args.cmd == "retrieve":
        from retrieval import retrieve_context
        result = retrieve_context(" ".join(args.query), mode=args.mode, budget_tokens=args.budget_tokens,
                                  use_cache=not args.no_cache, sync=not args.no_sync)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(result["context"], end="")
            print(f"[retrieval chars={result['characters']} approx_tokens={result['estimated_tokens']} (estimate only); files_read={result['source_files_read']}; cache_hit={str(result['cache_hit']).lower()}]")
    elif args.cmd == "deps":
        from retrieval import ensure_synced, find_affected_tests
        ensure_synced()
        rel = args.path.replace("\\", "/").strip("/")
        if args.affected_tests:
            for path, depth in find_affected_tests([rel]):
                print(f"{path}\tlikely importer depth={depth}; verify test references before claiming coverage")
        else:
            db = connect()
            if args.incoming:
                rows = db.execute("SELECT source,target FROM resolved_imports WHERE target=? ORDER BY source", (rel,)).fetchall()
            else:
                rows = [(rel, target) for (target,) in db.execute("SELECT target FROM imports WHERE source=? ORDER BY target", (rel,)).fetchall()]
            db.close()
            for source, target in rows:
                print(f"{source}\t->\t{target}")
    elif args.cmd == "init-manifest":
        initialize_manifest()
        print(f"Created {SOURCES.relative_to(ROOT)}")
    elif args.cmd == "attest":
        if not args.confirm_reviewed:
            raise SystemExit("Review every referenced source file before attesting.")
        attest(args.note)
        print(f"Updated source hashes for {args.note}")
    elif args.cmd == "knowledge-audit":
        print(json.dumps(audit_knowledge(), ensure_ascii=False, indent=2))
    else:
        groups = duplicates()
        print(json.dumps([{"sha256": h, "paths": p} for h, p in groups], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
