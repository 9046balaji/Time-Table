#!/usr/bin/env python3
"""Render all architecture-as-code diagrams to SVG, PNG, and PDF artifacts.

Supports:
  - Draw.io Desktop CLI (*.drawio -> svg, png, pdf)
  - Mermaid CLI (*.mmd -> svg, png, pdf)
  - D2 CLI (*.d2 -> svg, png, pdf)
  - PlantUML via Java JAR (*.puml -> svg, png)
  - Structurizr via Docker (workspace.dsl -> validate + export plantuml/mermaid)
  - Python Diagrams (*.py -> png) via isolated `architecture` Conda env
  - Optional static analysis (pyreverse / madge / dependency-cruiser)

Usage:
  python scripts/generate_diagrams.py [--skip-structurizr] [--skip-static]
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ARCH_DIR = REPO_ROOT / "docs" / "architecture"
MODEL_DIR = ARCH_DIR / "model"
SOURCE_DIR = ARCH_DIR / "source"
OUT_SVG = ARCH_DIR / "generated" / "svg"
OUT_PNG = ARCH_DIR / "generated" / "png"
OUT_PDF = ARCH_DIR / "generated" / "pdf"


def _find_tool(name: str, extra_paths: list[str] | None = None) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    for candidate in extra_paths or []:
        expanded = os.path.expandvars(candidate)
        if os.path.exists(expanded):
            return expanded
    return None


def _run(cmd: list[str], cwd: Path | None = None, check: bool = False) -> subprocess.CompletedProcess[str]:
    print(f"  > {' '.join(cmd)}")
    return subprocess.run(
        cmd,
        cwd=str(cwd or REPO_ROOT),
        text=True,
        capture_output=True,
        check=check,
    )


def render_drawio() -> list[tuple[str, bool, str]]:
    exe = _find_tool(
        "drawio",
        [
            r"%ProgramFiles%\draw.io\draw.io.exe",
            r"%LOCALAPPDATA%\Programs\draw.io\draw.io.exe",
        ],
    )
    results: list[tuple[str, bool, str]] = []
    if not exe:
        return [("drawio", False, "draw.io Desktop CLI not found")]
    for src in sorted(SOURCE_DIR.glob("*.drawio")):
        for fmt, out_dir in [("svg", OUT_SVG), ("png", OUT_PNG), ("pdf", OUT_PDF)]:
            out_file = out_dir / f"{src.stem}.{fmt}"
            cmd = [exe, "--export", "--format", fmt, "--output", str(out_file), "--border", "12"]
            if fmt == "png":
                cmd.extend(["--scale", "2"])
            cmd.append(str(src))
            res = _run(cmd)
            ok = res.returncode == 0 and out_file.exists() and out_file.stat().st_size > 0
            results.append((f"drawio:{src.stem}.{fmt}", ok, (res.stderr or res.stdout).strip()[:200]))
    return results


def render_mermaid() -> list[tuple[str, bool, str]]:
    exe = _find_tool("mmdc", [r"%APPDATA%\npm\mmdc.cmd"])
    results: list[tuple[str, bool, str]] = []
    if not exe:
        return [("mmdc", False, "Mermaid CLI (mmdc) not found")]
    puppeteer_cfg = REPO_ROOT / ".doc-tools" / "puppeteer-edge.json"
    for src in sorted(SOURCE_DIR.glob("*.mmd")):
        for fmt, out_dir in [("svg", OUT_SVG), ("png", OUT_PNG), ("pdf", OUT_PDF)]:
            out_file = out_dir / f"{src.stem}.{fmt}"
            cmd = [exe, "-i", str(src), "-o", str(out_file), "-b", "white"]
            if puppeteer_cfg.exists():
                cmd.extend(["-p", str(puppeteer_cfg)])
            if fmt == "png":
                cmd.extend(["-s", "2"])
            res = _run(cmd)
            ok = res.returncode == 0 and out_file.exists() and out_file.stat().st_size > 0
            results.append((f"mmdc:{src.stem}.{fmt}", ok, (res.stderr or res.stdout).strip()[:200]))
    return results


def render_d2() -> list[tuple[str, bool, str]]:
    exe = _find_tool("d2", [r"%ProgramFiles%\D2\d2.exe"])
    results: list[tuple[str, bool, str]] = []
    if not exe:
        return [("d2", False, "D2 CLI not found")]
    for src in sorted(SOURCE_DIR.glob("*.d2")):
        for fmt, out_dir in [("svg", OUT_SVG), ("png", OUT_PNG), ("pdf", OUT_PDF)]:
            out_file = out_dir / f"{src.stem}.{fmt}"
            res = _run([exe, "--pad", "24", str(src), str(out_file)])
            ok = res.returncode == 0 and out_file.exists() and out_file.stat().st_size > 0
            results.append((f"d2:{src.stem}.{fmt}", ok, (res.stderr or res.stdout).strip()[:200]))
    return results


def render_plantuml() -> list[tuple[str, bool, str]]:
    java = _find_tool("java")
    jar = os.path.expandvars(r"%USERPROFILE%\.local\tools\architecture\plantuml.jar")
    results: list[tuple[str, bool, str]] = []
    if not java or not os.path.exists(jar):
        return [("plantuml", False, f"java or plantuml.jar missing ({jar})")]
    for src in sorted(SOURCE_DIR.glob("*.puml")):
        for fmt, out_dir in [("svg", OUT_SVG), ("png", OUT_PNG)]:
            out_file = out_dir / f"{src.stem}.{fmt}"
            res = _run([java, "-jar", jar, f"-t{fmt}", "-o", str(out_dir), str(src)])
            ok = res.returncode == 0 and out_file.exists() and out_file.stat().st_size > 0
            results.append((f"plantuml:{src.stem}.{fmt}", ok, (res.stderr or res.stdout).strip()[:200]))
    return results


def render_python_diagrams() -> list[tuple[str, bool, str]]:
    arch_py = _find_tool(
        "arch-python",
        [
            r"C:\ProgramData\anaconda3\envs\architecture\python.exe",
            r"%USERPROFILE%\.conda\envs\architecture\python.exe",
        ],
    )
    results: list[tuple[str, bool, str]] = []
    if not arch_py:
        return [("diagrams", False, "architecture conda env python not found")]
    env = os.environ.copy()
    graphviz_bin = r"C:\Program Files\Graphviz\bin"
    if os.path.exists(graphviz_bin) and graphviz_bin not in env.get("PATH", ""):
        env["PATH"] = f"{graphviz_bin};{env.get('PATH', '')}"
    for src in sorted(SOURCE_DIR.glob("*.py")):
        print(f"  > {arch_py} {src}")
        res = subprocess.run([arch_py, str(src)], cwd=str(REPO_ROOT), env=env, text=True, capture_output=True)
        out_png = OUT_PNG / f"{src.stem}.png"
        ok = res.returncode == 0 and out_png.exists() and out_png.stat().st_size > 0
        results.append((f"diagrams:{src.stem}.png", ok, (res.stderr or res.stdout).strip()[:200]))
    return results


STRUCTURIZR_IMAGE = (
    "structurizr/structurizr@sha256:"
    "8aebde645a7cc8d3b9e1e774cd6d75a84ce45d74ae70eb783876182fe7db31a2"
)


def render_structurizr() -> list[tuple[str, bool, str]]:
    docker = _find_tool("docker")
    dsl = MODEL_DIR / "workspace.dsl"
    if not docker or not dsl.exists():
        return [("structurizr", False, "docker or workspace.dsl missing")]
    results: list[tuple[str, bool, str]] = []
    export_dir = SOURCE_DIR / "structurizr_exports"
    export_dir.mkdir(parents=True, exist_ok=True)
    # Validate & inspect DSL using pinned official structurizr/structurizr digest
    res_val = _run([
        docker, "run", "--rm",
        "-v", f"{ARCH_DIR}:/usr/local/structurizr:ro",
        STRUCTURIZR_IMAGE,
        "validate", "-workspace", "/usr/local/structurizr/model/workspace.dsl",
    ])
    results.append(("structurizr:validate", res_val.returncode == 0, (res_val.stderr or res_val.stdout).strip()[:200]))
    res_insp = _run([
        docker, "run", "--rm",
        "-v", f"{ARCH_DIR}:/usr/local/structurizr:ro",
        STRUCTURIZR_IMAGE,
        "inspect", "-workspace", "/usr/local/structurizr/model/workspace.dsl",
    ])
    results.append(("structurizr:inspect", res_insp.returncode == 0, (res_insp.stderr or res_insp.stdout).strip()[:200]))
    if res_val.returncode == 0:
        res_exp = _run([
            docker, "run", "--rm",
            "-v", f"{ARCH_DIR}:/usr/local/structurizr:ro",
            "-v", f"{export_dir}:/output",
            STRUCTURIZR_IMAGE,
            "export", "-workspace", "/usr/local/structurizr/model/workspace.dsl",
            "-format", "plantuml/c4plantuml", "-output", "/output",
        ])
        puml_files = list(export_dir.glob("*.puml"))
        results.append(("structurizr:export-c4plantuml", res_exp.returncode == 0 and bool(puml_files), f"{len(puml_files)} files"))
    return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-structurizr", action="store_true")
    parser.add_argument("--only", choices=["drawio", "mermaid", "d2", "plantuml", "diagrams", "structurizr"])
    args = parser.parse_args()

    for d in (OUT_SVG, OUT_PNG, OUT_PDF):
        d.mkdir(parents=True, exist_ok=True)

    all_results: list[tuple[str, bool, str]] = []
    runners = [
        ("drawio", render_drawio),
        ("mermaid", render_mermaid),
        ("d2", render_d2),
        ("plantuml", render_plantuml),
        ("diagrams", render_python_diagrams),
    ]
    if not args.skip_structurizr:
        runners.append(("structurizr", render_structurizr))

    for name, fn in runners:
        if args.only and args.only != name:
            continue
        print(f"\n[{name.upper()}]")
        all_results.extend(fn())

    print("\n=== SUMMARY ===")
    failed = 0
    for label, ok, detail in all_results:
        status = "PASS" if ok else "FAIL"
        if not ok:
            failed += 1
        suffix = f" ({detail})" if detail and not ok else (f" [{detail}]" if detail and label.startswith("structurizr:export") else "")
        print(f"  [{status}] {label}{suffix}")
    print(f"Total: {len(all_results)} | Passed: {len(all_results) - failed} | Failed: {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
