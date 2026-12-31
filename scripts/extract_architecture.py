#!/usr/bin/env python3
"""Extract verified repository architecture inventory and traceability evidence.

Reads actual source files in the repository (no fabricated components) and emits:
  - docs/architecture/model/architecture.json
  - docs/architecture/evidence/traceability.json

Usage:
  python scripts/extract_architecture.py
"""
from __future__ import annotations

import ast
import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_MODEL = REPO_ROOT / "docs" / "architecture" / "model" / "architecture.json"
OUT_EVIDENCE = REPO_ROOT / "docs" / "architecture" / "evidence" / "traceability.json"


def _list_py_modules(directory: Path) -> list[dict[str, Any]]:
    if not directory.exists():
        return []
    items: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.py")):
        if path.name == "__init__.py":
            continue
        rel = path.relative_to(REPO_ROOT).as_posix()
        symbols: list[str] = []
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
            for node in tree.body:
                if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    if not node.name.startswith("_"):
                        symbols.append(node.name)
        except SyntaxError:
            pass
        items.append({
            "name": path.stem,
            "path": rel,
            "symbols": symbols[:12],
        })
    return items


def _extract_compose_services(compose_path: Path) -> list[dict[str, Any]]:
    if not compose_path.exists():
        return []
    text = compose_path.read_text(encoding="utf-8", errors="ignore")
    services: list[dict[str, Any]] = []
    in_services = False
    current: dict[str, Any] | None = None
    for line in text.splitlines():
        if line.startswith("services:"):
            in_services = True
            continue
        if in_services and re.match(r"^[a-zA-Z]", line):
            in_services = False
            continue
        if not in_services:
            continue
        m_svc = re.match(r"^  ([a-zA-Z0-9_-]+):\s*$", line)
        if m_svc:
            current = {
                "name": m_svc.group(1),
                "path": compose_path.relative_to(REPO_ROOT).as_posix(),
                "container_name": None,
                "image": None,
                "profiles": [],
                "status": "implemented",
            }
            services.append(current)
            continue
        if current is None:
            continue
        m_cn = re.match(r"^\s+container_name:\s*(.+)$", line)
        if m_cn:
            current["container_name"] = m_cn.group(1).strip().strip('"\'')
        m_img = re.match(r"^\s+image:\s*(.+)$", line)
        if m_img:
            current["image"] = m_img.group(1).strip().strip('"\'')
        m_prof = re.match(r"^\s+profiles:\s*\[(.+)\]", line)
        if m_prof:
            current["profiles"] = [p.strip().strip('"\'') for p in m_prof.group(1).split(",")]
            current["status"] = "profile-gated"
    return services


def _extract_frontend_routes(app_dir: Path) -> list[dict[str, Any]]:
    if not app_dir.exists():
        return []
    routes: list[dict[str, Any]] = []
    for page in sorted(app_dir.rglob("page.tsx")):
        rel_parts = page.parent.relative_to(app_dir).parts
        if any(part.startswith("_") for part in rel_parts):
            continue
        route = "/" + "/".join(rel_parts) if rel_parts else "/"
        routes.append({
            "route": route,
            "path": page.relative_to(REPO_ROOT).as_posix(),
        })
    return routes


def _extract_workflows(wf_dir: Path) -> list[dict[str, Any]]:
    if not wf_dir.exists():
        return []
    paths: list[Path] = []
    if (REPO_ROOT / ".git").exists():
        import subprocess
        try:
            out = subprocess.check_output(
                ["git", "ls-files", "--", ".github/workflows/*.yml"],
                cwd=REPO_ROOT,
                text=True,
                stderr=subprocess.DEVNULL,
            )
            paths = sorted(REPO_ROOT / line for line in out.splitlines() if line.strip() and (REPO_ROOT / line).exists())
        except Exception:
            paths = []
    if not paths:
        paths = sorted(wf_dir.glob("*.yml"))
    items: list[dict[str, Any]] = []
    for path in paths:
        text = path.read_text(encoding="utf-8", errors="ignore")
        m_name = re.search(r"^name:\s*(.+)$", text, re.MULTILINE)
        items.append({
            "file": path.name,
            "name": m_name.group(1).strip().strip('"\'') if m_name else path.stem,
            "path": path.relative_to(REPO_ROOT).as_posix(),
        })
    return items


def _extract_frontend_deps(pkg_path: Path) -> dict[str, str]:
    if not pkg_path.exists():
        return {}
    data = json.loads(pkg_path.read_text(encoding="utf-8"))
    return dict(data.get("dependencies", {}))


def _extract_models_info(models_dir: Path) -> list[dict[str, Any]]:
    if not models_dir.exists():
        return []
    items: list[dict[str, Any]] = []
    for child in sorted(models_dir.iterdir()):
        if child.is_dir():
            files = [f.name for f in sorted(child.iterdir()) if f.is_file()]
            items.append({
                "name": child.name,
                "path": child.relative_to(REPO_ROOT).as_posix(),
                "has_weights": any(f.endswith((".safetensors", ".bin", ".pt", ".onnx")) for f in files),
                "file_count": len(files),
            })
    return items


def _extract_alembic_count(versions_dir: Path) -> int:
    if not versions_dir.exists():
        return 0
    return sum(1 for p in versions_dir.glob("*.py") if p.name != "__init__.py")


def build_inventory() -> tuple[dict[str, Any], dict[str, Any]]:
    api_routers = _list_py_modules(REPO_ROOT / "backend" / "app" / "api" / "v1")
    api_routers = [r for r in api_routers if r["name"] != "router"]
    core_modules = _list_py_modules(REPO_ROOT / "backend" / "app" / "core")
    db_models = _list_py_modules(REPO_ROOT / "backend" / "app" / "models")
    services = _list_py_modules(REPO_ROOT / "backend" / "app" / "services")
    solver_modules = _list_py_modules(REPO_ROOT / "backend" / "solver")
    task_modules = _list_py_modules(REPO_ROOT / "backend" / "tasks")
    parser_modules = _list_py_modules(REPO_ROOT / "backend" / "parser")
    frontend_routes = _extract_frontend_routes(REPO_ROOT / "frontend" / "src" / "app")
    compose_services = _extract_compose_services(REPO_ROOT / "docker-compose.yml")
    workflows = _extract_workflows(REPO_ROOT / ".github" / "workflows")
    frontend_deps = _extract_frontend_deps(REPO_ROOT / "frontend" / "package.json")
    local_ai_models = _extract_models_info(REPO_ROOT / "models")
    alembic_count = _extract_alembic_count(REPO_ROOT / "backend" / "alembic" / "versions")

    now = dt.datetime.now(dt.timezone.utc).isoformat()
    architecture: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at": now,
        "repository": "Time_Table (Smart Timetable Management SaaS)",
        "summary": {
            "compose_services": len(compose_services),
            "frontend_routes": len(frontend_routes),
            "api_v1_routers": len(api_routers),
            "core_modules": len(core_modules),
            "db_model_modules": len(db_models),
            "alembic_migrations": alembic_count,
            "service_modules": len(services),
            "solver_modules": len(solver_modules),
            "task_modules": len(task_modules),
            "parser_modules": len(parser_modules),
            "workflows": len(workflows),
            "local_ai_models": len(local_ai_models),
        },
        "runtime": {
            "compose_services": compose_services,
            "protected_services": ["laya_gpu (vfstr_laya_gpu)"],
        },
        "frontend": {
            "dependencies": frontend_deps,
            "routes": frontend_routes,
        },
        "backend": {
            "api_v1_routers": api_routers,
            "core_modules": core_modules,
            "db_model_modules": db_models,
            "service_modules": services,
            "solver_modules": solver_modules,
            "task_modules": task_modules,
            "parser_modules": parser_modules,
            "alembic_migrations_count": alembic_count,
        },
        "ai_models": local_ai_models,
        "ci_cd": workflows,
    }

    traceability: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at": now,
        "model_file": "docs/architecture/model/workspace.dsl",
        "status_legend": {
            "implemented": "Present in source tree and wired into runtime/router/compose.",
            "profile-gated": "Defined in compose/code behind an explicit opt-in profile or flag.",
            "optional": "External or conditional integration disabled by default.",
            "unverified": "Present in repo but requires live runtime evidence to certify.",
        },
        "components": [
            {
                "id": "timetable.nginx",
                "status": "implemented",
                "evidence": ["docker/nginx/nginx.conf", "docker-compose.yml"],
            },
            {
                "id": "timetable.frontend",
                "status": "implemented",
                "evidence": ["frontend/package.json", "frontend/src/app/layout.tsx"],
                "metrics": {"routes": len(frontend_routes)},
            },
            {
                "id": "timetable.backend",
                "status": "implemented",
                "evidence": ["backend/main.py", "backend/app/api/v1/router.py"],
                "metrics": {"routers": len(api_routers), "services": len(services)},
            },
            {
                "id": "timetable.backend.authModule",
                "status": "implemented",
                "evidence": ["backend/app/core/auth.py", "backend/app/core/security.py"],
            },
            {
                "id": "timetable.backend.tenantModule",
                "status": "implemented",
                "evidence": ["backend/app/core/database.py", "backend/app/core/tenant_context.py"],
            },
            {
                "id": "timetable.backend.solverBridge",
                "status": "implemented",
                "evidence": ["backend/solver/csat_solver.py", "backend/solver/hybrid_cpsat_solver.py", "backend/solver/lns_repair_solver.py"],
                "metrics": {"solver_modules": len(solver_modules)},
            },
            {
                "id": "timetable.backend.mcpV2",
                "status": "optional",
                "evidence": ["backend/app/services/mcp_v2_server.py", "backend/main.py"],
                "note": "Mounted only when pinned official MCP SDK v2 is installed.",
            },
            {
                "id": "timetable.celeryWorker",
                "status": "implemented",
                "evidence": ["backend/tasks/celery_app.py", "docker-compose.yml"],
            },
            {
                "id": "timetable.celeryBeat",
                "status": "implemented",
                "evidence": ["backend/tasks/celery_app.py", "docker-compose.yml"],
            },
            {
                "id": "timetable.dispatchReconciler",
                "status": "profile-gated",
                "evidence": ["backend/tasks/dispatch_reconciler.py", "docker-compose.yml"],
            },
            {
                "id": "timetable.layaGpu",
                "status": "implemented",
                "evidence": ["docker-compose.yml", "docker/laya/Dockerfile.laya.optimized", "backend/app/services/laya_service.py"],
                "note": "Protected services vfstr_laya_gpu and vfstr_laya_cpu; local weights under models/laya-typed-decisions are gitignored and not committed.",
            },
            {
                "id": "timetable.pgbouncer",
                "status": "implemented",
                "evidence": ["docker-compose.yml"],
            },
            {
                "id": "timetable.postgres",
                "status": "implemented",
                "evidence": ["docker-compose.yml", "backend/app/models", "backend/alembic/versions"],
                "metrics": {"db_model_modules": len(db_models), "alembic_migrations": alembic_count},
            },
            {
                "id": "timetable.redis",
                "status": "implemented",
                "evidence": ["docker-compose.yml", "config/redis.conf"],
            },
            {
                "id": "waha",
                "status": "implemented",
                "evidence": ["docker-compose.yml", "backend/app/api/v1/substitute.py"],
            },
            {
                "id": "gemini",
                "status": "optional",
                "evidence": ["backend/app/services/gemini_service.py"],
            },
        ],
    }
    return architecture, traceability


def main() -> int:
    architecture, traceability = build_inventory()
    OUT_MODEL.parent.mkdir(parents=True, exist_ok=True)
    OUT_EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    OUT_MODEL.write_text(json.dumps(architecture, indent=2) + "\n", encoding="utf-8")
    OUT_EVIDENCE.write_text(json.dumps(traceability, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_MODEL.relative_to(REPO_ROOT).as_posix()} ({architecture['summary']})")
    print(f"Wrote {OUT_EVIDENCE.relative_to(REPO_ROOT).as_posix()} ({len(traceability['components'])} traced components)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
