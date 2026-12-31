"""Run repository quality checks and write a machine-readable summary.

This runner intentionally reports missing optional scanners instead of silently
pretending they passed. It never starts Docker or accesses application data.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
REPORT = ROOT / ".quality" / "quality-report.json"


def command_for(label: str) -> list[str] | None:
    python = [sys.executable]
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    node = shutil.which("node")
    advanced_python_tool_dirs = [
        ROOT / ".quality" / "advanced-tools" / "Scripts",
        ROOT / ".quality" / "advanced-tools" / "bin",
        ROOT / ".quality" / "diag-venv" / "Scripts",
        ROOT / ".quality" / "diag-venv" / "bin",
        ROOT / ".quality" / "py-tools" / "Scripts",
        ROOT / ".quality" / "py-tools" / "bin",
    ]
    standalone_security_tool_dirs = [
        ROOT / ".quality" / "security-tools",
        ROOT / ".quality" / "security-tools" / "gitleaks_8.30.1_windows_x64",
        ROOT / ".quality" / "security-tools" / "shellcheck-v0.12.0",
    ]

    def find_quality_tool(name: str) -> str | None:
        aliases = {
            "hadolint": ["hadolint", "hadolint.exe", "hadolint-windows-x86_64.exe"],
            "gitleaks": ["gitleaks", "gitleaks.exe"],
            "shellcheck": ["shellcheck", "shellcheck.exe"],
        }
        names = aliases.get(name, [name, f"{name}.exe"] if os.name == "nt" else [name])
        for directory in [*advanced_python_tool_dirs, *standalone_security_tool_dirs]:
            for candidate_name in names:
                candidate = directory / candidate_name
                if candidate.is_file():
                    return str(candidate)
        for directory in [ROOT / ".quality" / "security-tools"]:
            if directory.is_dir():
                for candidate in directory.rglob("*"):
                    if candidate.is_file() and candidate.name in names:
                        return str(candidate)
        return shutil.which(name)

    if label == "ruff":
        exe = shutil.which("ruff")
        return [exe, "check", "backend", "scripts", "--config", "config/quality/ruff.toml", "--no-cache", "--output-format", "json"] if exe else None
    if label == "pyrefly":
        exe = shutil.which("pyrefly")
        return [exe, "check"] if exe else None
    if label == "mypy":
        exe = shutil.which("mypy")
        return [exe, "backend/app", "backend/solver", "backend/parser", "backend/tasks", "--config-file", "config/quality/mypy.ini", "--no-incremental", "--show-error-codes", "--no-error-summary"] if exe else None
    if label == "pytest":
        return python + ["-m", "pytest", "backend/tests", "--local-only", "-m", "not slow", "-v", "--tb=short"]
    if label == "tsc":
        return [node, "node_modules/typescript/bin/tsc", "--noEmit", "--incremental", "false"] if node else None
    if label == "eslint":
        return [node, "node_modules/eslint/bin/eslint.js", "src"] if node else None
    if label == "vitest":
        return [node, "node_modules/vitest/vitest.mjs", "run"] if node else None
    if label == "next-build":
        return [node, "node_modules/next/dist/bin/next", "build"] if node else None
    if label == "jscpd":
        script = ROOT / ".quality" / "tooling" / "node_modules" / "jscpd" / "run-jscpd.js"
        if node and script.is_file():
            return [
                node,
                str(script),
                "--config",
                "config/quality/.jscpd.json",
                "backend/app",
                "backend/solver",
                "backend/parser",
                "backend/tasks",
                "frontend/src",
            ]
        exe = shutil.which("jscpd")
        return [exe, "--config", "config/quality/.jscpd.json", "backend/app", "backend/solver", "backend/parser", "backend/tasks", "frontend/src"] if exe else None
    if label == "radon":
        exe = find_quality_tool("radon")
        return [exe, "cc", "--json", "backend/app", "backend/solver", "backend/parser", "backend/tasks", "scripts"] if exe else None
    if label == "import-linter":
        exe = find_quality_tool("lint-imports")
        return [exe] if exe else None
    if label == "hardcoding-python-ast":
        return python + ["scripts/hardcoding_audit.py", "python"]
    if label == "hardcoding-ruff-plr2004":
        return python + [
            "-m", "ruff", "check",
            "backend/app", "backend/solver", "backend/parser", "backend/tasks",
            "backend/alembic", "scripts",
            "--config", "config/quality/ruff.toml", "--no-cache", "--select", "PLR2004", "--output-format", "json",
        ]
    if label == "hardcoding-python-properties":
        isolated_python = next(
            (path for path in (ROOT / ".quality" / "diag-venv" / "Scripts" / "python.exe", ROOT / ".quality" / "diag-venv" / "bin" / "python") if path.is_file()),
            Path(sys.executable),
        )
        return [str(isolated_python), "-m", "pytest", "scripts/tests/test_hardcoding_audit.py", "--local-only", "-q", "--tb=short", "-o", "addopts="]
    if label == "hardcoding-typescript-ast":
        return [node, "scripts/hardcoding-audit.cjs"] if node else None
    if label == "hardcoding-typescript-properties":
        return [node, "--test", "scripts/tests/hardcoding-audit.test.cjs"] if node else None
    if label == "hardcoding-semgrep":
        exe = find_quality_tool("semgrep")
        rules = ROOT / "config" / "semgrep" / "hardcoding.yml"
        if not exe or not rules.is_file():
            return None
        return [exe, "scan", "--metrics=off", "--jobs", "1", "--error", "--config", str(rules), "backend/app", "backend/solver", "backend/parser", "backend/tasks", "frontend/src"]
    if label == "hardcoding-eslint":
        node = shutil.which("node")
        if not node:
            return None
        # ESLint's no-magic-numbers rule is run as an inventory warning here;
        # institution-specific string/default guards are enforced by Semgrep.
        return [node, "node_modules/eslint/bin/eslint.js", "src", "--format", "json", "--rule", 'no-magic-numbers: ["warn", {"ignore": [-1, 0, 1], "ignoreArrayIndexes": true}]']
    if label == "npm-audit":
        node = shutil.which("node")
        npm = shutil.which("npm") or shutil.which("npm.cmd")
        if not node or not npm:
            return None
        npm_cli = Path(npm).resolve().parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
        return [node, str(npm_cli), "audit", "--json", "--audit-level=high"] if npm_cli.is_file() else None
    if label in {"bandit", "pip-audit", "semgrep", "gitleaks", "hadolint", "shellcheck"}:
        exe = find_quality_tool(label)
        if not exe:
            return None
        if label == "bandit":
            return [exe, "-r", "backend/app", "backend/solver", "backend/parser", "backend/tasks", "-ll"]
        if label == "pip-audit":
            return [exe, "-r", "backend/requirements.txt"]
        if label == "semgrep":
            return [exe, "scan", "--metrics=off", "--config", "p/security-audit", "--error", "backend/app", "backend/solver", "backend/parser", "backend/tasks", "frontend/src"]
        if label == "gitleaks":
            helper = ROOT / "scripts" / "gitleaks_scoped_scan.py"
            return [sys.executable, str(helper)] if helper.is_file() else None
        if label == "hadolint":
            dockerfiles = [
                path
                for path in (
                    ROOT / "docker" / "laya" / "Dockerfile.laya.optimized",
                    ROOT / "backend" / "Dockerfile",
                    ROOT / "frontend" / "Dockerfile",
                    ROOT / "docker" / "waha" / "Dockerfile",
                )
                if path.is_file()
            ]
            return [exe, *[str(path.relative_to(ROOT)) for path in dockerfiles]] if dockerfiles else None
        scripts = []
        script_root = ROOT / "scripts"
        if script_root.is_dir():
            excluded = {"node_modules", ".venv", ".quality", ".git", "logs", "waha_sessions", "__pycache__"}
            for current, directories, filenames in os.walk(script_root):
                directories[:] = [name for name in directories if name not in excluded]
                scripts.extend(Path(current) / filename for filename in filenames if filename.endswith(".sh"))
        scripts = sorted(set(scripts))
        return [exe, *scripts] if scripts else None
    return None


CHECKS = {
    "backend": ["ruff", "pyrefly", "mypy"],
    "frontend": ["eslint", "tsc"],
    "security": ["bandit", "pip-audit", "npm-audit", "semgrep", "gitleaks", "hadolint", "shellcheck"],
    "tests": ["pytest", "vitest"],
    "build": ["next-build"],
    "advanced-static": ["jscpd", "radon", "import-linter"],
    "hardcoding": [
        "hardcoding-python-ast",
        "hardcoding-ruff-plr2004",
        "hardcoding-python-properties",
        "hardcoding-typescript-ast",
        "hardcoding-typescript-properties",
        "hardcoding-eslint",
        "hardcoding-semgrep",
    ],
}


def version_command_for(label: str) -> list[str] | None:
    command = command_for(label)
    if not command:
        return None
    if label == "jscpd":
        return command[:2] + ["--version"]
    if label == "radon":
        return command[:1] + ["--version"]
    if label == "import-linter":
        return command + ["--version"]
    if label in {"bandit", "pip-audit", "semgrep", "hadolint", "shellcheck"}:
        return [command[0], "--version"]
    if label == "gitleaks":
        search_roots = [ROOT / ".quality" / "security-tools", ROOT / ".quality" / "diag-venv" / "Scripts"]
        exe = shutil.which("gitleaks")
        if not exe:
            exe = next(
                (
                    str(path)
                    for root in search_roots
                    if root.is_dir()
                    for path in root.rglob("gitleaks.exe" if os.name == "nt" else "gitleaks")
                    if path.is_file()
                ),
                None,
            )
        if not exe:
            return None
        return [exe, "version"]
    return None


def run_check(label: str) -> dict[str, Any]:
    command = command_for(label)
    if command is None:
        return {"check": label, "status": "unavailable", "exit_code": None}
    cwd = FRONTEND if label in {"eslint", "tsc", "vitest", "next-build", "npm-audit", "hardcoding-eslint"} else ROOT
    env = os.environ.copy()
    # Avoid writing bytecode caches to source directories during verification.
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if label in {"hardcoding-semgrep", "semgrep"}:
        semgrep_data = ROOT / ".quality" / "semgrep-config-home"
        semgrep_data.mkdir(parents=True, exist_ok=True)
        env["XDG_CONFIG_HOME"] = str(semgrep_data)
        env["SEMGREP_SEND_METRICS"] = "off"
        env["PYTHONUTF8"] = "1"
        semgrep_parent = str(Path(command[0]).resolve().parent)
        env["PATH"] = semgrep_parent + os.pathsep + env.get("PATH", "")
    elif label in {"pytest", "ruff", "pyrefly", "mypy", "hardcoding-python-ast", "hardcoding-ruff-plr2004", "hardcoding-python-properties"}:
        env["PYTHONNOUSERSITE"] = "1"
    if label == "hardcoding-eslint":
        # Use flat config when present (ESLint 9+), otherwise fall back to legacy .eslintrc.
        if not (FRONTEND / "eslint.config.mjs").is_file() and not (FRONTEND / "eslint.config.js").is_file():
            env["ESLINT_USE_FLAT_CONFIG"] = "false"
        env["NODE_NO_WARNINGS"] = "1"
    if label == "radon":
        env["RADONCFG"] = str(ROOT / "config" / "quality" / "radon.cfg")
    if label == "import-linter":
        backend_root = str(ROOT / "backend")
        existing_pythonpath = env.get("PYTHONPATH")
        env["PYTHONPATH"] = os.pathsep.join(
            part for part in (backend_root, existing_pythonpath) if part
        )
    if label == "pytest":
        # Match the repository's offline CI lane; never inherit a user's live DB URL.
        env.update(
            DATABASE_URL="sqlite+aiosqlite:///:memory:",
            SECRET_KEY="quality-check-only-secret-key-32-bytes-minimum",
            WHATSAPP_GATEWAY_MODE="waha",
            WAHA_WEBHOOK_HMAC_KEY="quality-check-only-webhook-secret",
            PYTHONUNBUFFERED="1",
        )
    if label == "npm-audit":
        npm_cache = ROOT / ".quality" / "npm-cache"
        npm_cache.mkdir(parents=True, exist_ok=True)
        env["npm_config_cache"] = str(npm_cache)
    try:
        version_command = version_command_for(label)
        version = None
        if version_command:
            try:
                version_result = subprocess.run(
                    version_command,
                    cwd=FRONTEND if label == "npm-audit" else ROOT,
                    env=env,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    capture_output=True,
                    check=False,
                    timeout=15,
                )
                if version_result.returncode == 0:
                    version = (version_result.stdout or version_result.stderr).strip()[:300]
            except (OSError, subprocess.TimeoutExpired):
                pass
        timeouts = {
            "pytest": 240,
            "next-build": 600,
            "bandit": 1800,
            "pip-audit": 900,
            "semgrep": 1800,
            "hardcoding-semgrep": 900,
            "gitleaks": 900,
            "npm-audit": 300,
        }
        timeout_seconds = timeouts.get(label, 180)
        print(f"RUNNING {label} (timeout {timeout_seconds}s)", flush=True)
        process = subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=os.name != "nt",
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
        )
        try:
            output, _ = process.communicate(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                taskkill = shutil.which("taskkill")
                if taskkill:
                    try:
                        subprocess.run(
                            [taskkill, "/PID", str(process.pid), "/T", "/F"],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            check=False,
                            timeout=20,
                        )
                    except subprocess.TimeoutExpired:
                        process.kill()
                else:
                    process.kill()
            else:
                os.killpg(process.pid, signal.SIGKILL)
            output, _ = process.communicate()
            return {
                "check": label,
                "status": "timed_out",
                "exit_code": process.returncode,
                "timeout_seconds": timeout_seconds,
                "output_tail": redact_output((output or "")[-6000:]),
            }
        record = {
            "check": label,
            "status": "passed" if process.returncode == 0 else "failed",
            "exit_code": process.returncode,
            "command": command,
            "output_tail": redact_output((output or "")[-6000:]),
        }
        if label in {"hardcoding-python-ast", "hardcoding-typescript-ast"}:
            try:
                inventory = json.loads(output)
                record["files_scanned"] = inventory.get("files_scanned")
                record["candidate_count"] = inventory.get("finding_count")
                record["candidate_findings"] = inventory.get("findings", [])
                record["syntax_error_count"] = len(inventory.get("syntax_errors", []))
                if record["syntax_error_count"]:
                    record["status"] = "failed"
            except json.JSONDecodeError:
                record["status"] = "failed"
        elif label == "hardcoding-eslint":
            try:
                eslint_results = json.loads(output)
                record["files_scanned"] = len(eslint_results)
                record["candidate_count"] = sum(item.get("warningCount", 0) for item in eslint_results)
                record["error_count"] = sum(item.get("errorCount", 0) for item in eslint_results)
                if record["error_count"]:
                    record["status"] = "failed"
            except json.JSONDecodeError:
                record["status"] = "failed"
        elif label == "hardcoding-ruff-plr2004":
            try:
                ruff_findings = json.loads(output)
                record["candidate_count"] = len(ruff_findings)
                record["rule"] = "PLR2004"
                record["blocking"] = False
                record["candidate_findings"] = [
                    {
                        "file": os.path.relpath(finding.get("filename", ""), ROOT),
                        "line": finding.get("location", {}).get("row"),
                        "column": finding.get("location", {}).get("column"),
                        "message": finding.get("message"),
                    }
                    for finding in ruff_findings
                ]
                if process.returncode not in {0, 1}:
                    record["status"] = "failed"
                else:
                    record["status"] = "passed"
            except json.JSONDecodeError:
                record["status"] = "failed"
        if version:
            record["tool_version"] = redact_output(version)
        if label == "npm-audit":
            try:
                audit = json.loads(output)
                record["vulnerability_counts"] = audit.get("metadata", {}).get("vulnerabilities", {})
                record["vulnerabilities"] = [
                    {"package": package, "severity": item.get("severity"), "fix_available": item.get("fixAvailable")}
                    for package, item in audit.get("vulnerabilities", {}).items()
                ]
            except json.JSONDecodeError:
                pass
        elif label == "ruff":
            try:
                findings = json.loads(output)
                counts: dict[str, int] = {}
                for finding in findings:
                    code = finding.get("code") or "unknown"
                    counts[code] = counts.get(code, 0) + 1
                record["finding_count"] = len(findings)
                record["finding_counts"] = counts
                record["findings"] = [
                    {
                        "code": finding.get("code"),
                        "file": os.path.relpath(finding.get("filename", ""), ROOT),
                        "line": finding.get("location", {}).get("row"),
                        "column": finding.get("location", {}).get("column"),
                        "message": finding.get("message"),
                    }
                    for finding in findings
                ]
                if findings:
                    record["status"] = "failed"
            except json.JSONDecodeError:
                pass
        else:
            match = re.search(r"(?:INFO\s+|Found\s+)(\d+)\s+errors?", output)
            if match:
                record["finding_count"] = int(match.group(1))
                if int(match.group(1)) > 0:
                    record["status"] = "failed"
            elif label == "mypy":
                record["finding_count"] = len(re.findall(r": error:.*\[[^\]]+\]", output))
                if record["finding_count"]:
                    record["status"] = "failed"
            if label == "pyrefly":
                record["findings"] = [
                    {
                        "severity": "error",
                        "message": match.group(1),
                        "code": match.group(2),
                        "file": match.group(3),
                        "line": int(match.group(4)),
                        "column": int(match.group(5)),
                    }
                    for match in re.finditer(
                        r"ERROR (.*?) \[([a-z-]+)\]\s*\n\s+-->\s+([^\r\n:]+):(\d+):(\d+)",
                        output,
                    )
                ]
            elif label == "mypy":
                record["findings"] = [
                    {
                        "severity": "error",
                        "file": match.group(1),
                        "line": int(match.group(2)),
                        "message": match.group(3),
                        "code": match.group(4),
                    }
                    for match in re.finditer(
                        r"(?m)^([^\r\n]+?):(\d+): error: (.*?) \[([^\]]+)\]$",
                        output,
                    )
                ]
        return record
    except OSError as exc:
        return {"check": label, "status": "blocked", "exit_code": None, "error": str(exc)}


def redact_output(value: str) -> str:
    """Mask common credential-shaped output before persisting command logs."""
    value = re.sub(
        r"(?i)(api[_-]?key|access[_-]?token|secret|password|client[_-]?secret)(\s*[:=]\s*)[^\s,;]+",
        r"\1\2[REDACTED]",
        value,
    )
    return re.sub(r"(?i)bearer\s+[A-Za-z0-9._~+/-]+=*", "Bearer [REDACTED]", value)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=["backend", "frontend", "security", "tests", "build", "advanced-static", "hardcoding", "all", "fix"])
    parser.add_argument("--report", type=Path, default=REPORT)
    parser.add_argument("--files", nargs="+", help="Explicit files to apply safe Ruff fixes to (fix profile only).")
    args = parser.parse_args()
    if args.profile == "fix":
        if not args.files:
            parser.error("fix requires --files with one or more repository-relative Python paths")
        targets = []
        for name in args.files:
            path = (ROOT / name).resolve()
            if ROOT not in path.parents or path.suffix != ".py" or not path.is_file():
                parser.error(f"fix target must be an existing Python file within this repository: {name}")
            targets.append(str(path))
        ruff = shutil.which("ruff")
        if not ruff:
            parser.error("the Ruff executable is not available on PATH")
        command = [ruff, "check", "--fix", "--config", "config/quality/ruff.toml", *targets]
        return subprocess.run(command, cwd=ROOT, check=False).returncode
    selected = list(dict.fromkeys(sum(CHECKS.values(), []))) if args.profile == "all" else CHECKS[args.profile]
    results = [run_check(label) for label in selected]
    report = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "profile": args.profile,
        "root": str(ROOT),
        "results": results,
    }
    report_path = args.report if args.report.is_absolute() else ROOT / args.report
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for result in results:
        print(f"{result['status'].upper():11} {result['check']}")
    print(f"Report: {report_path}")
    return int(any(item["status"] != "passed" for item in results))


if __name__ == "__main__":
    raise SystemExit(main())
