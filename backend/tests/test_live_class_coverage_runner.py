"""Unit regressions for the live runner; no API or database is contacted."""
import asyncio
import importlib.util
from pathlib import Path

import pytest


script = Path(__file__).resolve().parents[1] / "scripts" / "run_live_44section_class_coverage.py"
spec = importlib.util.spec_from_file_location("live_coverage_runner", script)
assert spec is not None and spec.loader is not None
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)
pytestmark = pytest.mark.no_db


def draft(**updates):
    result = {
        "run_id": "our-job", "institution_id": 1, "status": "draft",
        "committed_version_id": 262,
        "outcome": {"persistence_status": "COMMITTED", "publishable": False,
                    "class_coverage_status": "COMPLETE_AGAINST_RECONCILED_SOURCE_DEMAND"},
    }
    result.update(updates)
    return result


def test_production_run_id_and_outcome_contract_accepts_draft():
    assert runner.accepted_draft_version(draft(), "our-job") == 262


def test_generation_payload_defaults_to_persisting_known_source_faculty():
    payload = runner.generation_payload(["II AIML-A"], environ={})
    assert payload["provisional_class_coverage"] is True
    assert payload["provisional_use_known_faculty"] is True
    assert payload["provisional_persist_known_faculty"] is True
    assert payload["defer_room_assignment"] is True
    assert payload["publish_if_complete"] is False


def test_generation_payload_allows_explicit_staffing_opt_out():
    payload = runner.generation_payload(["II AIML-A"], environ={
        "PROVISIONAL_USE_KNOWN_FACULTY": "0",
        "PROVISIONAL_PERSIST_KNOWN_FACULTY": "0",
    })
    assert payload["provisional_use_known_faculty"] is False
    assert payload["provisional_persist_known_faculty"] is False


@pytest.mark.parametrize("changes", [
    {"run_id": "other-job"}, {"institution_id": 2}, {"status": "published"},
    {"status": "failed"}, {"status": "cancelled"}, {"committed_version_id": None},
    {"outcome": {}}, {"id": "conflicting-job"},
])
def test_incorrect_job_or_unsafe_outcome_cannot_pass(changes):
    with pytest.raises(RuntimeError):
        runner.accepted_draft_version(draft(**changes), "our-job")


def test_poll_stops_on_production_draft_terminal_status():
    assert asyncio.run(runner.poll_job(lambda: draft(), "our-job", attempts=1)) == draft()


def test_poll_timeout_raises_instead_of_selecting_latest_version():
    async def no_sleep(_):
        pass
    with pytest.raises(TimeoutError):
        asyncio.run(runner.poll_job(lambda: draft(status="running"), "our-job",
                                    attempts=2, sleep=no_sleep))


@pytest.mark.parametrize("change", [
    {"entries": 1617}, {"sections": 43}, {"assigned_rooms": 1},
    {"null_rooms": 1617}, {"is_current": True},
])
def test_persisted_count_or_publication_violation_fails(change):
    counts = dict(entries=1618, sections=44, assigned_rooms=0, null_rooms=1618,
                  is_current=False, expected_entries=1618, expected_sections=44)
    counts.update(change)
    with pytest.raises(RuntimeError):
        runner.verify_counts(**counts)


def source_fixture():
    source = dict(id=10, institution_id=1, section_id=20, subject_id=30,
                  lecture_slots_needed=1, tutorial_slots_needed=0, lab_slots_needed=2)
    base = dict(section_subject_id=10, institution_id=1, section_id=20, subject_id=30)
    placements = [dict(base, component_type=c) for c in ("L", "P", "P")]
    return source, placements


def test_exact_source_component_demand_passes():
    source, placements = source_fixture()
    runner.verify_source_demand(placements, [source])


def test_source_staffing_keeps_component_lead_and_practical_support_roles():
    source, placements = source_fixture()
    source.update(lecture_faculty_id=41, tutorial_faculty_id=41,
                  lab_lead_faculty_id=41, lab_co_faculty_ids=[42, 41])
    for placement in placements:
        placement["faculty_ids"] = [41, 42] if placement["component_type"] == "P" else [41]
    runner.verify_source_staffing(placements, [source], {41, 42})


def test_source_staffing_rejects_wrong_component_lead_or_unmapped_support():
    source, placements = source_fixture()
    source.update(lecture_faculty_id=41, tutorial_faculty_id=41,
                  lab_lead_faculty_id=41, lab_co_faculty_ids=[42, 999])
    for placement in placements:
        placement["faculty_ids"] = [41, 42] if placement["component_type"] == "P" else [41]
    placements[-1]["faculty_ids"] = [41, 999]
    with pytest.raises(RuntimeError, match="faculty differs from exact source roles"):
        runner.verify_source_staffing(placements, [source], {41, 42})


@pytest.mark.parametrize("field,value", [("section_subject_id", 99), ("institution_id", 2),
                                        ("section_id", 99), ("subject_id", 99),
                                        ("component_type", "T")])
def test_equal_total_with_wrong_source_or_component_fails(field, value):
    source, placements = source_fixture()
    placements[0][field] = value
    with pytest.raises(RuntimeError):
        runner.verify_source_demand(placements, [source])
