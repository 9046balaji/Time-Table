#!/usr/bin/env python3
"""
Automated GitHub Actions CI/CD Failure Log & Diagnostics Collector
===================================================================
Automatically detects failing GitHub Actions workflow runs, downloads
failed step logs, artifacts, and full run traces, and generates an
actionable diagnostic summary.

Usage:
  python scripts/fetch_ci_failures.py                   # Check latest run on current branch
  python scripts/fetch_ci_failures.py --run-id 12345678 # Collect logs for specific run
  python scripts/fetch_ci_failures.py --watch           # Watch in-progress run and capture logs on failure
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path


def run_command(cmd, check=False):
    """Executes a command and returns (returncode, stdout, stderr)."""
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace"
    )
    if check and proc.returncode != 0:
        raise RuntimeError(f"Command '{' '.join(cmd)}' failed:\n{proc.stderr}")
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def get_current_repo():
    """Gets owner/repo from git or gh."""
    ret, out, _ = run_command(["gh", "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"])
    if ret == 0 and out:
        return out
    return "9046balaji/Time-Table"


def get_runs(limit=5):
    """Fetches recent workflow runs as JSON."""
    ret, out, err = run_command([
        "gh", "run", "list",
        "--limit", str(limit),
        "--json", "databaseId,status,conclusion,workflowName,headBranch,headSha,createdAt,url"
    ])
    if ret != 0:
        print(f"[ERROR] Failed to fetch runs via gh CLI: {err}")
        return []
    try:
        return json.loads(out)
    except Exception as e:
        print(f"[ERROR] Failed to parse gh output: {e}")
        return []


def collect_run_failure(run_id, output_dir=None):
    """Collects all logs, failure diagnostics, and artifacts for a specific run."""
    run_id = str(run_id)
    if not output_dir:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_dir = Path("logs") / "ci_failures" / f"run_{run_id}_{ts}"
    else:
        output_dir = Path(output_dir)

    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"\n[+] Collecting failure diagnostics for Run ID: {run_id}")
    print(f"    Target directory: {output_dir}")

    # 1. Fetch failed steps log
    print("[1/4] Extracting failed step logs (--log-failed)...")
    ret, failed_logs, _ = run_command(["gh", "run", "view", run_id, "--log-failed"])
    failed_log_path = output_dir / "failed_steps.log"
    failed_log_path.write_text(failed_logs, encoding="utf-8")

    # 2. Fetch full run log
    print("[2/4] Downloading full run log...")
    full_log_path = output_dir / "full_run.log"
    ret, full_logs, _ = run_command(["gh", "run", "view", run_id, "--log"])
    full_log_path.write_text(full_logs, encoding="utf-8")

    # 3. Download artifacts (if any)
    print("[3/4] Downloading uploaded build/test artifacts...")
    artifacts_dir = output_dir / "artifacts"
    artifacts_dir.mkdir(exist_ok=True)
    ret, _, err = run_command(["gh", "run", "download", run_id, "-D", str(artifacts_dir)])
    has_artifacts = ret == 0 and any(artifacts_dir.iterdir())
    if not has_artifacts:
        shutil.rmtree(artifacts_dir, ignore_errors=True)
        print("    No uploaded artifacts found for this run.")
    else:
        print(f"    Artifacts saved to {artifacts_dir}")

    # 4. Generate Diagnostic Summary
    print("[4/4] Generating executive failure summary...")
    summary_path = output_dir / "DIAGNOSTIC_SUMMARY.md"
    summary_content = [
        f"# CI/CD Failure Diagnostic Report — Run {run_id}",
        f"- **Timestamp:** {datetime.now().isoformat()}",
        f"- **Run URL:** https://github.com/{get_current_repo()}/actions/runs/{run_id}",
        "",
        "## Failed Steps Extract",
        "```",
        failed_logs[-3000:] if len(failed_logs) > 3000 else failed_logs,
        "```",
        "",
        "## Saved Files",
        f"- Failed steps log: `{failed_log_path.name}`",
        f"- Full execution log: `{full_log_path.name}`",
    ]
    if has_artifacts:
        summary_content.append(f"- Artifacts folder: `artifacts/`")

    summary_path.write_text("\n".join(summary_content), encoding="utf-8")
    print(f"\n[SUCCESS] Failure diagnostics compiled successfully:")
    print(f"   --> {summary_path}")
    return str(summary_path)


def watch_in_progress(interval=10, timeout=600):
    """Watches current in-progress runs and captures failure logs if any fail."""
    print("[*] Monitoring in-progress workflow runs...")
    start_time = time.time()
    seen_failures = set()

    while time.time() - start_time < timeout:
        runs = get_runs(limit=5)
        in_progress = [r for r in runs if r.get("status") in ("in_progress", "queued")]
        completed = [r for r in runs if r.get("status") == "completed"]

        for r in completed:
            run_id = str(r["databaseId"])
            if r.get("conclusion") == "failure" and run_id not in seen_failures:
                seen_failures.add(run_id)
                print(f"\n[!] Detected FAILED run: {r.get('workflowName')} (ID: {run_id})")
                collect_run_failure(run_id)

        if not in_progress:
            print("[*] All observed workflows have finished.")
            break

        time.sleep(interval)


def main():
    parser = argparse.ArgumentParser(description="Automated GitHub Actions Failure Collector")
    parser.add_argument("--run-id", type=int, help="Specific GitHub run ID to inspect")
    parser.add_argument("--watch", action="store_true", help="Monitor active workflows and auto-download on failure")
    parser.add_argument("--limit", type=int, default=5, help="Number of recent runs to check")
    args = parser.parse_args()

    if args.run_id:
        collect_run_failure(args.run_id)
        return

    if args.watch:
        watch_in_progress()
        return

    runs = get_runs(limit=args.limit)
    if not runs:
        print("No workflow runs found.")
        return

    print("Recent Workflow Runs:")
    for r in runs:
        status_sym = "✓" if r.get("conclusion") == "success" else ("✗" if r.get("conclusion") == "failure" else "⏳")
        print(f"  [{status_sym}] {r.get('workflowName', 'Workflow')} - Run {r.get('databaseId')} ({r.get('status')}/{r.get('conclusion')})")

    failed_runs = [r for r in runs if r.get("conclusion") == "failure"]
    if failed_runs:
        latest_failed = failed_runs[0]
        print(f"\nAuto-collecting diagnostics for most recent failed run: {latest_failed['databaseId']} ({latest_failed['workflowName']})")
        collect_run_failure(latest_failed['databaseId'])
    else:
        print("\nAll recent runs passed successfully! No failure logs to collect.")


if __name__ == "__main__":
    main()

