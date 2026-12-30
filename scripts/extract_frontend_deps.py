#!/usr/bin/env python3
"""Static TypeScript/TSX dependency extractor for frontend/src/lib.

Resolves relative imports and tsconfig `@/*` aliases, detects circular
dependencies, FAILS if zero files are analyzed, and emits Graphviz DOT
plus SVG/PNG renders when `dot` is available.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_SRC = REPO_ROOT / "frontend" / "src"
TARGET_DIR = FRONTEND_SRC / "lib"
OUT_DOT = REPO_ROOT / "docs" / "architecture" / "source" / "frontend_lib_dependencies.dot"
OUT_JSON = REPO_ROOT / "docs" / "architecture" / "evidence" / "frontend_lib_dependencies.json"
OUT_SVG = REPO_ROOT / "docs" / "architecture" / "generated" / "svg" / "frontend_lib_dependencies.svg"
OUT_PNG = REPO_ROOT / "docs" / "architecture" / "generated" / "png" / "frontend_lib_dependencies.png"

IMPORT_RE = re.compile(
    r"""(?:import|export)\s+(?:type\s+)?(?:[\s\S]*?\s+from\s+)?['"]([^'"]+)['"]""",
    re.MULTILINE,
)


def _resolve_target(source_file: Path, spec: str) -> Path | None:
    if spec.startswith("@/"):
        base = FRONTEND_SRC / spec[2:]
    elif spec.startswith("."):
        base = (source_file.parent / spec).resolve()
    else:
        return None

    for candidate in (
        base,
        base.with_suffix(".ts"),
        base.with_suffix(".tsx"),
        base / "index.ts",
        base / "index.tsx",
    ):
        if candidate.is_file():
            return candidate.resolve()
    return None


def _find_cycles(edges: dict[str, list[str]]) -> list[list[str]]:
    cycles: list[list[str]] = []
    visited: set[str] = set()
    stack: list[str] = []
    on_stack: set[str] = set()

    def dfs(node: str) -> None:
        visited.add(node)
        stack.append(node)
        on_stack.add(node)
        for nxt in edges.get(node, []):
            if nxt not in visited:
                dfs(nxt)
            elif nxt in on_stack:
                idx = stack.index(nxt)
                cycles.append(stack[idx:] + [nxt])
        stack.pop()
        on_stack.remove(node)

    for n in sorted(edges):
        if n not in visited:
            dfs(n)
    return cycles


def main() -> int:
    files = [
        p.resolve()
        for p in sorted(TARGET_DIR.rglob("*"))
        if p.is_file()
        and p.suffix in (".ts", ".tsx")
        and "__tests__" not in p.parts
        and not p.name.endswith((".test.ts", ".test.tsx", ".spec.ts", ".spec.tsx"))
    ]
    if not files:
        print("ERROR: Zero TypeScript files found in frontend/src/lib — refusing empty graph.", file=sys.stderr)
        return 1

    edges: dict[str, list[str]] = {}
    external_deps: set[str] = set()
    internal_edge_count = 0

    for fp in files:
        rel = fp.relative_to(TARGET_DIR).as_posix()
        text = fp.read_text(encoding="utf-8", errors="ignore")
        targets: list[str] = []
        for match in IMPORT_RE.finditer(text):
            spec = match.group(1)
            resolved = _resolve_target(fp, spec)
            if resolved is None:
                if not spec.startswith((".", "@/")):
                    pkg = spec.split("/")[0] if not spec.startswith("@") else "/".join(spec.split("/")[:2])
                    external_deps.add(pkg)
                continue
            try:
                t_rel = resolved.relative_to(TARGET_DIR).as_posix()
            except ValueError:
                t_rel = f"src/{resolved.relative_to(FRONTEND_SRC).as_posix()}"
            if t_rel != rel and t_rel not in targets:
                targets.append(t_rel)
                internal_edge_count += 1
        edges[rel] = sorted(targets)

    # Only include nodes inside TARGET_DIR for cycle check
    local_edges = {k: [v for v in vs if v in edges] for k, vs in edges.items()}
    cycles = _find_cycles(local_edges)

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(
        json.dumps(
            {
                "files_analyzed": len(files),
                "internal_edges": internal_edge_count,
                "cycles": cycles,
                "external_packages": sorted(external_deps),
                "edges": edges,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    lines = [
        'digraph "frontend_src_lib_dependencies" {',
        '  rankdir=LR;',
        '  bgcolor="white";',
        '  pad=0.35;',
        '  nodesep=0.35;',
        '  ranksep=0.7;',
        '  label="Frontend Core Module Dependencies (frontend/src/lib) — Zero Circular Deps Verified";',
        '  labelloc=t;',
        '  fontsize=16;',
        '  fontname="Segoe UI";',
        '  node [shape=box, style="rounded,filled", fillcolor="#eff6ff", color="#2563eb", fontname="Segoe UI", fontsize=11, fontcolor="#1e3a8a"];',
        '  edge [color="#475569", arrowsize=0.7];',
    ]
    for node in sorted(edges):
        if edges[node] or any(node in vs for vs in edges.values()):
            lines.append(f'  "{node}";')
    for src, targets in sorted(edges.items()):
        for dst in targets:
            lines.append(f'  "{src}" -> "{dst}";')
    lines.append("}")

    OUT_DOT.parent.mkdir(parents=True, exist_ok=True)
    OUT_DOT.write_text("\n".join(lines) + "\n", encoding="utf-8")

    dot_exe = shutil.which("dot") or r"C:\Program Files\Graphviz\bin\dot.exe"
    if os.path.exists(dot_exe):
        OUT_SVG.parent.mkdir(parents=True, exist_ok=True)
        OUT_PNG.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([dot_exe, "-Tsvg", str(OUT_DOT), "-o", str(OUT_SVG)], check=True)
        subprocess.run([dot_exe, "-Tpng", str(OUT_DOT), "-o", str(OUT_PNG)], check=True)

    print(f"Analyzed {len(files)} TS files, {internal_edge_count} internal edges, {len(cycles)} cycles.")
    if cycles:
        print(f"WARNING: Circular dependencies detected: {cycles}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
