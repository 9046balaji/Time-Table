import importlib.util
import hashlib
import json
from pathlib import Path
import pytest

@pytest.fixture
def evidence():
    spec = importlib.util.spec_from_file_location('release_evidence', Path(__file__).resolve().parents[2] / 'scripts/generate_unified_release_evidence_report.py')
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def artifact(tmp_path):
    source = tmp_path / 'source.py'
    source.write_text('value = 1\n')
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    (tmp_path / 'summary.json').write_text(json.dumps({'selected': 1, 'passed': 1, 'failed': 0, 'errors': 0, 'skipped': 0, 'exit_code': 0, 'coverage_complete': True, 'source_changed': []}))
    (tmp_path / 'source_provenance.json').write_text(json.dumps({'before': {'source.py': digest}, 'after': {'source.py': digest}}))
    return source

def test_current_artifact_requires_matching_contents(tmp_path, evidence):
    source = artifact(tmp_path)
    assert evidence.inspect_artifact(tmp_path, tmp_path)['status'] == 'CURRENT_PASS'
    source.write_text('value = 2\n')
    assert evidence.inspect_artifact(tmp_path, tmp_path)['status'] == 'UNVERIFIED'

def test_successful_counts_do_not_override_source_drift(tmp_path, evidence):
    artifact(tmp_path)
    summary = json.loads((tmp_path / 'summary.json').read_text())
    summary['source_changed'] = ['source.py']
    (tmp_path / 'summary.json').write_text(json.dumps(summary))
    assert evidence.inspect_artifact(tmp_path, tmp_path)['status'] == 'UNVERIFIED'

def test_missing_provenance_is_not_current_pass(tmp_path, evidence):
    artifact(tmp_path)
    (tmp_path / 'source_provenance.json').unlink()
    assert evidence.inspect_artifact(tmp_path, tmp_path)['status'] == 'UNVERIFIED'

def test_report_does_not_convert_test_passes_into_phase_approvals(evidence):
    rendered = evidence.render_report([{'artifact': 'a', 'status': 'CURRENT_PASS', 'passed': 1, 'selected': 1, 'issues': []}], 'abc', True)
    assert '| P00 |' in rendered and '| P19 |' in rendered
    assert 'VERIFIED PASS' not in rendered
    assert rendered.count('NOT_ESTABLISHED:') == 20
