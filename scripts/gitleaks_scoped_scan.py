"""Scan first-party source trees for secrets without walking local data artifacts."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUALITY = ROOT / ".quality"
SCOPES = (
    "backend/app",
    "backend/solver",
    "backend/parser",
    "backend/tasks",
    "backend/alembic",
    "backend/tests",
    "frontend/src",
    "frontend/scripts",
    "frontend/e2e",
    "scripts",
    ".github",
)


def find_gitleaks() -> str | None:
    found = shutil.which("gitleaks")
    if found:
        return found
    roots = (
        QUALITY / "security-tools",
        QUALITY / "diag-venv" / "Scripts",
        QUALITY / "diag-venv" / "bin",
    )
    executable = "gitleaks.exe" if sys.platform == "win32" else "gitleaks"
    for root in roots:
        if root.is_dir():
            match = next((item for item in root.rglob(executable) if item.is_file()), None)
            if match:
                return str(match)
    return None


def main() -> int:
    executable = find_gitleaks()
    if not executable:
        print("Gitleaks executable is unavailable", file=sys.stderr)
        return 127
    QUALITY.mkdir(parents=True, exist_ok=True)
    targets = [scope for scope in SCOPES if (ROOT / scope).is_dir()]
    if not targets:
        print("No first-party source directories were found", file=sys.stderr)
        return 2

    failed = False
    for scope in targets:
        slug = scope.replace("/", "-").replace("\\", "-").replace(".", "dot")
        report = QUALITY / f"gitleaks-{slug}.json"
        command = [
            executable,
            "dir",
            "--config",
            str(ROOT / "config" / "quality" / ".gitleaks.toml"),
            "--redact",
            "--no-banner",
            "--report-format",
            "json",
            "--report-path",
            str(report),
            str(ROOT / scope),
        ]
        print(f"Gitleaks scope: {scope}", flush=True)
        result = subprocess.run(
            command,
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        print(f"Gitleaks exit for {scope}: {result.returncode}", flush=True)
        failed |= result.returncode != 0
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
