"""P19 static and unit smoke checks for selected release-contract helpers.

These tests do not form a full release gate. They check enum/seed-file shape,
helper behavior, Celery configuration, a synthetic ConflictChecker example,
static manifest fields, and tenant-context behavior. Live draft evidence and
per-component demand parity are covered separately by test_p19_live_draft_evidence.
They do not establish external policy approval or close all P00-P19 gates.
"""
import json
import os
from pathlib import Path
import pytest

from app.schemas.academic_policy import PolicyTopic
from backend.solver.conflict_checker import ConflictChecker
from backend.tasks.celery_app import celery_app
import backend.tasks.solve_job_tasks
import backend.tasks.solver_tasks
import backend.tasks.exam_tasks
import backend.tasks.substitute_offer_tasks


def _find_repo_path(*subpaths: str) -> Path:
    """Resolve a relative path from the repo root on host or container."""
    base_dir = Path(__file__).resolve().parents[2]
    cand = base_dir.joinpath(*subpaths)
    if cand.exists():
        return cand
    cand_alt = Path("/app").joinpath(*subpaths)
    if cand_alt.exists():
        return cand_alt
    return cand


def test_p19_gate_01_required_policy_topic_identifiers():
    """Smoke check that required topic identifiers exist in the policy enum."""
    required_topics = {
        "BELL_TIMES", "WEEKLY_QUOTAS", "LIBRARY", "COUNSELLING", "MINORS",
        "YEAR4_SL", "YEAR3_SL", "LAB_SPAN", "GPU_ROOMS", "TAS",
        "RELIEF", "CREDITS", "SAT_P8",
    }
    defined_topics = {topic.value for topic in PolicyTopic}
    assert required_topics.issubset(defined_topics), (
        f"Missing required academic policy topics: {required_topics - defined_topics}"
    )


def test_p19_gate_02_seed_directive_shape():
    """Check seed directive count and required fields; live course parity is separate."""
    directives_path = _find_repo_path("data", "seed", "combined_cohort_directives.json")
    assert directives_path.is_file(), f"Directives file not found at {directives_path}"
    
    with open(directives_path, "r", encoding="utf-8") as f:
        directives = json.load(f)
    
    assert len(directives) == 26, f"Expected exactly 26 combined cohort directives, found {len(directives)}"
    
    empty_secondaries = []
    for d in directives:
        code = d.get("id")
        sec_names = d.get("secondary_sections") or []
        if not sec_names or len(sec_names) == 0:
            empty_secondaries.append(code)
            
        # Verify valid structure
        assert d.get("primary_section"), f"Directive {code} missing primary_section"
        assert d.get("subject_code"), f"Directive {code} missing subject_code"
        assert d.get("designated_room"), f"Directive {code} missing designated_room"
        
    assert len(empty_secondaries) == 0, f"Found combined cohorts with empty secondaries: {empty_secondaries}"


def test_p19_gate_03_roomless_placement_invariants():
    """Check classification helpers using synthetic version snapshots."""
    from app.services.class_coverage_draft import (
        ROOM_PENDING_PROFILE,
        PROVISIONAL_CLASS_COVERAGE_PROFILE,
        is_room_pending_version,
        is_provisional_class_coverage_version,
    )
    
    class MockVersion:
        def __init__(self, snapshot):
            self.constraint_config_snapshot = snapshot

    # Positive draft config
    draft_version = MockVersion({
        "acceptance_profile": ROOM_PENDING_PROFILE,
        "defer_room_assignment": True,
        "provisional_class_coverage": True,
    })
    assert is_room_pending_version(draft_version) is True
    assert is_provisional_class_coverage_version(draft_version) is True
    
    # Negative operational config
    operational_version = MockVersion({
        "acceptance_profile": "OPERATIONAL_TIMETABLE_V1",
        "defer_room_assignment": False,
        "provisional_class_coverage": False,
    })
    assert is_room_pending_version(operational_version) is False
    assert is_provisional_class_coverage_version(operational_version) is False


def test_p19_gate_04_configured_acknowledgement_flags():
    """Check configured acknowledgement options; this does not simulate worker loss."""
    assert celery_app.conf.task_acks_late is True
    assert celery_app.conf.task_reject_on_worker_lost is True
    assert celery_app.conf.worker_prefetch_multiplier == 1
    
    durable_task = celery_app.tasks.get("execute_durable_solve_job")
    assert durable_task is not None, "execute_durable_solve_job must be registered"
    assert durable_task.acks_late is True
    assert durable_task.reject_on_worker_lost is True


def test_p19_gate_05_conflict_checker_synthetic_smoke_case():
    """Smoke check ConflictChecker on a small synthetic roomless schedule."""
    checker = ConflictChecker()
    mock_entries = [
        {
            "section": "II AIML-A",
            "subject": "DS",
            "subject_code": "DS",
            "faculty": "Dr. S. Srikantha Reddy",
            "day": "MON",
            "period": 1,
            "room": None,
        },
        {
            "section": "II AIML-B",
            "subject": "AI",
            "subject_code": "AI",
            "faculty": "Dr. B. Sudha Rani",
            "day": "MON",
            "period": 1,
            "room": None,
        },
    ]
    report = checker.detect(mock_entries, check_extended_rules=False)
    assert report.total_hard_violations == 0
    assert report.faculty_clashes == 0
    assert report.physical_room_clashes == 0


@pytest.mark.integration
def test_p19_gate_06_release_manifest_reconciliation():
    """Check selected static manifest fields and ensure open gates are not called approved."""
    manifest_path = _find_repo_path("docs", "RELEASE_MANIFEST_2026-11-18.json")
    assert manifest_path.is_file(), f"Manifest file not found at {manifest_path}"
    
    with open(manifest_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)
        
    assert manifest.get("manifest_version") == "1.0.0"
    assert manifest.get("operational_milestone") == "PROVISIONAL_CLASS_COVERAGE_ROOM_PENDING"
    
    # Data governance checks
    dg = manifest.get("data_governance", {})
    cdl = dg.get("canonical_demand_ledger", {})
    assert cdl.get("sections_count") == 44
    assert cdl.get("components_count") == 680
    assert cdl.get("total_contact_periods") == 1618
    assert cdl.get("distribution", {}).get("lecture_periods_L") == 973
    assert cdl.get("distribution", {}).get("tutorial_periods_T") == 201
    assert cdl.get("distribution", {}).get("practical_periods_P") == 444
    
    # 51-clash gate
    clash_gate = cdl.get("v5_baseline_clash_gate", {})
    assert clash_gate.get("room_clashes") == 51
    assert clash_gate.get("faculty_clashes") == 0
    assert clash_gate.get("verification_status") == "PASS"
    
    # External signoffs
    ext = manifest.get("external_administrative_signoffs", {})
    assert ext.get("EXT-01", {}).get("status") == "PERSISTED_AND_COMPILED_SIGN_OFF_PENDING"
    assert ext.get("EXT-02", {}).get("status") == "OPEN_INCOMPLETE_MAPPINGS_REVIEW_REQUIRED"
    assert ext.get("EXT-03", {}).get("action") == "Deferred for separate milestone"


def test_p19_gate_07_tenant_context_roundtrip():
    """Smoke check tenant context set/reset behavior, not database row isolation."""
    from app.core.tenant_context import current_institution_id, set_current_institution_id, reset_current_institution_id
    
    # Test context manager setting and clearing
    initial_id = current_institution_id()
    token = set_current_institution_id(42)
    try:
        assert current_institution_id() == 42
    finally:
        reset_current_institution_id(token)
    assert current_institution_id() == initial_id
