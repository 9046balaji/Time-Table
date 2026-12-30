"""Generate release evidence from explicit routed test artifacts; never infer phase approval."""
from __future__ import annotations
import argparse
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PHASES = {
    'P00': 'Baseline and tooling', 'P01': 'Correctness and persistence',
    'P02': 'Academic policy', 'P03': 'Master data', 'P04': 'Placement contracts',
    'P05': 'Rule compiler', 'P06': 'Durable jobs', 'P07': 'Multiple colleges',
    'P08': 'Full generation', 'P09': 'Performance', 'P10': 'Browser workflow',
    'P11': 'Substitution', 'P12': 'Tenant runtime parity', 'P13': 'Exams',
    'P14': 'Calendar integrations', 'P15': 'MCP', 'P16': 'Model gates',
    'P17': 'Alternative algorithms', 'P18': 'Recovery', 'P19': 'Release acceptance',
}

def inspect_artifact(directory: Path, root: Path = ROOT) -> dict:
    summary = json.loads((directory / 'summary.json').read_text(encoding='utf-8'))
    issues = []
    if any(summary.get(key, 0) for key in ('failed', 'errors', 'skipped', 'exit_code')):
        issues.append('failed, errored, skipped, or nonzero-exit selection')
    if summary.get('coverage_complete') is not True or summary.get('source_changed'):
        issues.append('incomplete coverage or source drift')
    if not isinstance(summary.get('selected'), int) or summary['selected'] <= 0:
        issues.append('missing selected test count')
    if summary.get('passed') != summary.get('selected'):
        issues.append('passed count does not equal selected count')
    provenance_path = directory / 'source_provenance.json'
    if not provenance_path.is_file():
        issues.append('missing source provenance')
    else:
        provenance = json.loads(provenance_path.read_text(encoding='utf-8'))
        before = provenance.get('before', {})
        after = provenance.get('after', {})
        if not before or before != after:
            issues.append('missing or inconsistent source snapshots')
        for relative, expected in after.items():
            path = (root / relative).resolve()
            if not path.is_relative_to(root.resolve()):
                issues.append('invalid provenance path')
                break
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                issues.append(f'current source differs: {relative}')
    return {'artifact': str(directory), 'passed': summary.get('passed', 0),
            'selected': summary.get('selected', 0), 'status': 'CURRENT_PASS' if not issues else 'UNVERIFIED',
            'issues': issues}

def render_report(artifacts: list[dict], revision: str, dirty: bool) -> str:
    lines = ['# Unified phase release evidence', '',
             f'Generated: {datetime.now(timezone.utc).isoformat()}',
             f'Git revision: `{revision}`; worktree modified: {dirty}', '',
             'Test selections are evidence for their selected cases. They do not establish academic approval, external provider acceptance, or completion of every phase.', '',
             '## Explicit test artifacts', '']
    if not artifacts:
        lines.append('No test artifacts supplied. Test verification is unavailable.')
    for artifact in artifacts:
        lines.append(f"- {artifact['artifact']}: {artifact['status']}; {artifact['passed']}/{artifact['selected']} selected cases passed.")
        lines.extend(f'  - {issue}' for issue in artifact['issues'])
    lines += ['', '## Phase closure', '', '| Phase | Scope | Closure |', '|---|---|---|']
    lines.extend(f'| {phase} | {title} | NOT_ESTABLISHED: phase-specific acceptance and approvals require review |' for phase, title in PHASES.items())
    lines += ['', 'Physical room allocation is an optional separate capability, outside the roomless class-coverage milestone.',
              'No live database facts or policy digest are asserted by this report. Use the live readback verifier and retain its evidence separately.', '']
    return '\n'.join(lines)

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifact', type=Path, action='append', default=[])
    parser.add_argument('--output', type=Path, default=ROOT / 'docs/UNIFIED_PHASE_RELEASE_EVIDENCE_REPORT_2026-11-20.md')
    args = parser.parse_args()
    artifacts = [inspect_artifact(path) for path in args.artifact]
    revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    dirty = bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT, text=True).strip())
    args.output.write_text(render_report(artifacts, revision, dirty), encoding='utf-8')
    print(f'Report written: {args.output}')
    return 0 if artifacts and all(item['status'] == 'CURRENT_PASS' for item in artifacts) else 1

if __name__ == '__main__':
    raise SystemExit(main())
