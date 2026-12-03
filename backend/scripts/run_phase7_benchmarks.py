"""Run the committed Phase 7 synthetic benchmark tiers and save raw evidence.

This runner does not change benchmark assertions or connect to a database. Each
finished tier is written immediately so partial runs still leave an artifact.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import time
from typing import Any
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.solver.multi_scale_benchmark import run_benchmark_tier


TIERS = ("SMALL_GULF_10", "MEDIUM_MULTI_44", "LARGE_DUALSHIFT_100")
DEFAULT_TIMEOUTS = {
    "SMALL_GULF_10": 30,
    "MEDIUM_MULTI_44": 45,
    "LARGE_DUALSHIFT_100": 180,
}


def _git(*args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", *args], cwd=ROOT, check=True, capture_output=True, text=True,
        )
        return result.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def _sha256(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()
    except OSError:
        return None


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def _sanitize_error(message: str) -> str:
    message = re.sub(r"(?i)[A-Z]:\\[^\r\n:]+", "<local-path>", message)
    message = re.sub(r"/(?:[^/\s]+/){2,}[^/\s:]+", "<local-path>", message)
    return message[:1000]


def _metadata(args: argparse.Namespace) -> dict[str, Any]:
    try:
        import ortools

        ortools_version = getattr(ortools, "__version__", "unknown")
    except Exception as exc:  # metadata collection should not prevent benchmark capture
        ortools_version = f"unavailable:{type(exc).__name__}"

    changed_paths = _git("status", "--porcelain")
    source_paths = (
        "backend/scripts/run_phase7_benchmarks.py",
        "backend/solver/conflict_checker.py",
        "backend/solver/csat_solver.py",
        "backend/solver/dynamic_constraint_compiler.py",
        "backend/solver/multi_scale_benchmark.py",
        "backend/app/services/solver_calendar_inputs.py",
        "backend/tests/test_phase7_benchmarks_security_and_recovery.py",
    )
    source_files = {path: _sha256(ROOT / path) for path in source_paths}
    return {
        "benchmark_kind": "synthetic_no_database",
        "repository_revision": _git("rev-parse", "HEAD"),
        "repository_branch": _git("branch", "--show-current"),
        "worktree_has_changes": bool(changed_paths),
        "worktree_changed_paths": [
            line[3:] for line in str(changed_paths or "").splitlines() if len(line) >= 4
        ],
        "phase7_source_revision": _git("rev-parse", "6d5ebdac^{commit}"),
        "source_sha256": source_files,
        "command": {
            "executable": Path(sys.executable).name,
            "script": "backend/scripts/run_phase7_benchmarks.py",
            "arguments": {
                "tiers": list(args.tiers),
                "seed": args.seed,
                "timeouts_seconds": args.timeouts,
                "use_hierarchical": True,
            },
        },
        "runtime": {
            "python_version": platform.python_version(),
            "python_implementation": platform.python_implementation(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "logical_cpu_count": os.cpu_count(),
            "ortools_version": ortools_version,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tiers", nargs="+", choices=TIERS, default=list(TIERS))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--small-timeout", type=int, default=DEFAULT_TIMEOUTS[TIERS[0]])
    parser.add_argument("--medium-timeout", type=int, default=DEFAULT_TIMEOUTS[TIERS[1]])
    parser.add_argument("--large-timeout", type=int, default=DEFAULT_TIMEOUTS[TIERS[2]])
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    args.timeouts = {
        TIERS[0]: args.small_timeout,
        TIERS[1]: args.medium_timeout,
        TIERS[2]: args.large_timeout,
    }

    started = datetime.now(timezone.utc)
    stamp = started.strftime("%Y%m%dT%H%M%SZ")
    output = args.output or ROOT / "verification_artifacts" / "phase7_benchmarks" / started.strftime("%Y%m%d") / f"benchmark_{stamp}_{uuid4().hex[:8]}.json"
    if not output.is_absolute():
        output = ROOT / output

    artifact: dict[str, Any] = {
        "schema_version": 1,
        "status": "running",
        "started_at_utc": started.isoformat(),
        "metadata": _metadata(args),
        "results": [],
    }
    _write(output, artifact)

    for tier in args.tiers:
        tier_started = datetime.now(timezone.utc)
        timer = time.perf_counter()
        entry: dict[str, Any] = {
            "tier": tier,
            "seed": args.seed,
            "timeout_seconds": args.timeouts[tier],
            "status": "running",
            "started_at_utc": tier_started.isoformat(),
        }
        artifact["results"].append(entry)
        _write(output, artifact)
        try:
            metrics = run_benchmark_tier(
                tier,
                seed=args.seed,
                timeout_seconds=args.timeouts[tier],
                use_hierarchical=True,
            )
            entry["status"] = "completed"
            entry["metrics"] = metrics
        except BaseException as exc:
            # Record failure and continue to later tiers. Avoid tracebacks that
            # could embed local paths or environment values in the artifact.
            entry["status"] = "error"
            entry["error_type"] = type(exc).__name__
            entry["error_message"] = _sanitize_error(str(exc))
        entry["duration_seconds"] = round(time.perf_counter() - timer, 3)
        entry["ended_at_utc"] = datetime.now(timezone.utc).isoformat()
        _write(output, artifact)
        print(f"{tier}: {entry['status']} in {entry['duration_seconds']}s")

    finished = datetime.now(timezone.utc)
    artifact["ended_at_utc"] = finished.isoformat()
    artifact["duration_seconds"] = round((finished - started).total_seconds(), 3)
    artifact["status"] = "completed" if all(item["status"] == "completed" for item in artifact["results"]) else "partial_or_failed"
    _write(output, artifact)
    print(f"Artifact: {output.relative_to(ROOT) if output.is_relative_to(ROOT) else output.name}")
    print(f"Run status: {artifact['status']}")
    return 0 if artifact["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
